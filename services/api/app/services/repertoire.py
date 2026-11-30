"""Repertoire check: learn the player's usual opening moves, then see where recent games left them.

The "book" is built only from the older games, so the recent games are checked against what the player
did before them. A position is in the book for one color when the player reached it in at least
MIN_GAMES older games with that color and played one move in at least MIN_SHARE percent of them.

Each recent game is walked from the start until something leaves the book:
- "you": the player chose a different move from their usual one;
- "opponent": the opponent played a move the player had never met in that position;
- "book_end": the player reached a position too rarely to have a usual move;
- None: the game stayed in the book for MAX_PLY plies.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import asdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Game, Move, Player
from .stats import ResultStats

MAX_PLY = 24  # follow the first 12 moves
MIN_GAMES = 4
MIN_SHARE = 50.0
DEFAULT_RECENT = 30
MIN_REFERENCE = 20  # older games needed before the check means anything


def _stats(gs: list[Game]) -> dict:
    s = ResultStats.from_games(gs)
    d = asdict(s)
    d["delta_ci95"] = list(s.delta_ci95) if s.delta_ci95 else None
    return d


def _move_no(ply: int) -> str:
    n = (ply + 1) // 2
    return f"{n}." if ply % 2 == 1 else f"{n}..."


def _load(session: Session, player: Player) -> tuple[list[Game], dict[int, list[Move]]]:
    games = list(
        session.scalars(select(Game).where(Game.player_id == player.id).order_by(Game.played_at, Game.id))
    )
    moves: dict[int, list[Move]] = defaultdict(list)
    q = (
        select(Move)
        .join(Game, Move.game_id == Game.id)
        .where(Game.player_id == player.id, Move.ply <= MAX_PLY)
        .order_by(Move.game_id, Move.ply)
    )
    for m in session.scalars(q):
        moves[m.game_id].append(m)
    return games, moves


def build_book(reference: list[Game], moves: dict[int, list[Move]]) -> tuple[dict, dict]:
    """Return (book, seen).

    book[(color, fen)] = {san, uci, fen_after, games, share_pct, games_by_move}
    seen[(color, fen)] = Counter of opponent moves (uci -> games) met in that position.
    """
    mine: dict[tuple[str, str], dict[tuple[str, str, str], list[Game]]] = defaultdict(lambda: defaultdict(list))
    seen: dict[tuple[str, str], Counter] = defaultdict(Counter)
    for g in reference:
        done: set[tuple[str, bool]] = set()  # count a position once per game
        for m in moves.get(g.id, []):
            if (m.fen_before, m.by_player) in done:
                continue
            done.add((m.fen_before, m.by_player))
            if m.by_player:
                mine[(g.color, m.fen_before)][(m.san, m.uci, m.fen_after)].append(g)
            else:
                seen[(g.color, m.fen_before)][m.uci] += 1

    book: dict[tuple[str, str], dict] = {}
    for key, by_move in mine.items():
        total = sum(len(gs) for gs in by_move.values())
        (san, uci, fen_after), gs = max(by_move.items(), key=lambda kv: len(kv[1]))
        share = 100 * len(gs) / total
        if total >= MIN_GAMES and share >= MIN_SHARE:
            book[key] = {
                "san": san,
                "uci": uci,
                "fen_after": fen_after,
                "games": total,
                "share_pct": round(share, 1),
                "games_by_move": {u: list(v) for (_, u, _), v in by_move.items()},
            }
    return book, seen


def check_game(game: Game, moves: list[Move], book: dict, seen: dict) -> dict:
    followed = 0
    for m in moves:
        key = (game.color, m.fen_before)
        if m.by_player:
            entry = book.get(key)
            if entry is None:
                return {"left_by": "book_end", "ply": m.ply, "fen": m.fen_before, "san": m.san, "followed_plies": followed}
            if m.uci != entry["uci"]:
                return {
                    "left_by": "you",
                    "ply": m.ply,
                    "fen": m.fen_before,
                    "san": m.san,
                    "uci": m.uci,
                    "book_san": entry["san"],
                    "book_uci": entry["uci"],
                    "book_share_pct": entry["share_pct"],
                    "win_pct_loss": None if m.win_pct_loss is None else round(m.win_pct_loss, 1),
                    "followed_plies": followed,
                }
        elif seen.get(key) and m.uci not in seen[key]:
            return {"left_by": "opponent", "ply": m.ply, "fen": m.fen_before, "san": m.san, "uci": m.uci, "followed_plies": followed}
        elif not seen.get(key) and followed > 0:
            # Their move comes from a position the player never reached after their own book move.
            return {"left_by": "book_end", "ply": m.ply, "fen": m.fen_before, "san": m.san, "followed_plies": followed}
        followed += 1
    return {"left_by": None, "ply": None, "followed_plies": followed}


def main_line(book: dict, seen: dict, replies_san: dict, color: str, start_fen: str) -> list[dict]:
    """The player's usual line for a color: their book move, then the opponent's most common reply."""
    out: list[dict] = []
    fen = start_fen
    my_turn = color == "white"
    visited: set[str] = set()
    for ply in range(1, MAX_PLY + 1):
        if fen in visited:
            break
        visited.add(fen)
        if my_turn:
            entry = book.get((color, fen))
            if not entry:
                break
            out.append({"ply": ply, "san": entry["san"], "by_player": True, "games": entry["games"], "share_pct": entry["share_pct"]})
            fen = entry["fen_after"]
        else:
            replies = seen.get((color, fen))
            if not replies:
                break
            uci, n = replies.most_common(1)[0]
            nxt = replies_san.get((fen, uci))
            if nxt is None:
                break
            san, fen_after = nxt
            out.append({"ply": ply, "san": san, "by_player": False, "games": n, "share_pct": round(100 * n / sum(replies.values()), 1)})
            fen = fen_after
        my_turn = not my_turn
    return out


def _line_text(line: list[dict]) -> str:
    parts = []
    for i, step in enumerate(line):
        if step["ply"] % 2 == 1:
            parts.append(f"{_move_no(step['ply'])} {step['san']}")
        elif i == 0:
            parts.append(f"{_move_no(step['ply'])} {step['san']}")
        else:
            parts.append(step["san"])
    return " ".join(parts)


def check(session: Session, player: Player, recent: int = DEFAULT_RECENT) -> dict:
    games, moves = _load(session, player)
    recent = max(5, min(recent, 200))
    if len(games) < MIN_REFERENCE + 5:
        return {"enough_games": False, "reference_games": len(games), "recent_games": 0, "needed": MIN_REFERENCE + 5}
    recent_n = min(recent, len(games) - MIN_REFERENCE)
    reference, latest = games[:-recent_n], games[-recent_n:]

    # Opponent replies are stored by UCI; remember SAN and resulting position for drawing main lines.
    replies_san: dict[tuple[str, str], tuple[str, str]] = {}
    for ms in moves.values():
        for m in ms:
            if not m.by_player:
                replies_san.setdefault((m.fen_before, m.uci), (m.san, m.fen_after))

    book, seen = build_book(reference, moves)
    start_fen = next((ms[0].fen_before for ms in moves.values() if ms and ms[0].ply == 1), None)

    checked = []
    for g in reversed(latest):  # newest first
        r = check_game(g, moves.get(g.id, []), book, seen)
        if r.get("ply"):
            r["move_label"] = f"{_move_no(r['ply'])} {r['san']}"
        checked.append(
            {
                "game_id": g.id,
                "played_at": g.played_at.isoformat(),
                "color": g.color,
                "result": g.result,
                "opponent": g.opp_name,
                "opening_name": g.opening_name,
                "speed": g.speed,
                **r,
            }
        )

    by_game = {g.id: g for g in latest}
    outcome: dict[str, list[Game]] = defaultdict(list)
    for c in checked:
        outcome[c["left_by"] or "stayed"].append(by_game[c["game_id"]])

    # Where you left your own lines, grouped by position and usual move.
    devs: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for c in checked:
        if c["left_by"] == "you":
            devs[(c["color"], c["fen"], c["book_uci"])].append(c)
    deviations = []
    for (color, fen, book_uci), cs in devs.items():
        entry = book[(color, fen)]
        usual_games = entry["games_by_move"].get(book_uci, [])
        other_games = [g for u, gs in entry["games_by_move"].items() if u != book_uci for g in gs]
        losses = [c["win_pct_loss"] for c in cs if c["win_pct_loss"] is not None]
        deviations.append(
            {
                "color": color,
                "fen": fen,
                "ply": cs[0]["ply"],
                "move_label": f"{_move_no(cs[0]['ply'])} {entry['san']}",
                "usual_san": entry["san"],
                "usual_uci": book_uci,
                "usual_share_pct": entry["share_pct"],
                "position_games": entry["games"],
                "usual_games": len(usual_games),
                "played": [
                    {"san": san, "uci": uci, "times": n}
                    for (san, uci), n in Counter((c["san"], c["uci"]) for c in cs).most_common()
                ],
                "times": len(cs),
                "recent_results": dict(Counter(c["result"] for c in cs)),
                "avg_win_pct_loss": round(sum(losses) / len(losses), 1) if losses else None,
                "usual_stats": _stats(usual_games),
                "other_stats": _stats(other_games) if other_games else None,
                "game_ids": [c["game_id"] for c in cs],
            }
        )
    deviations.sort(key=lambda d: (-d["times"], d["ply"]))

    # Opponent moves you had never met, grouped.
    sur: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for c in checked:
        if c["left_by"] == "opponent":
            sur[(c["color"], c["fen"], c["uci"])].append(c)
    surprises = [
        {
            "color": color,
            "fen": fen,
            "ply": cs[0]["ply"],
            "move_label": cs[0]["move_label"],
            "san": cs[0]["san"],
            "times": len(cs),
            "stats": _stats([by_game[c["game_id"]] for c in cs]),
            "game_ids": [c["game_id"] for c in cs],
        }
        for (color, fen, _), cs in sur.items()
    ]
    surprises.sort(key=lambda s: (-s["times"], s["ply"]))

    lines = {}
    for color in ("white", "black"):
        line = main_line(book, seen, replies_san, color, start_fen) if start_fen else []
        lines[color] = {
            "positions": sum(1 for (c, _) in book if c == color),
            "line": line,
            "text": _line_text(line),
        }

    followed = [c["followed_plies"] for c in checked]
    return {
        "enough_games": True,
        "reference_games": len(reference),
        "recent_games": len(latest),
        "settings": {"max_ply": MAX_PLY, "min_games": MIN_GAMES, "min_share_pct": MIN_SHARE},
        "summary": {
            "you_left": len(outcome["you"]),
            "opponent_left": len(outcome["opponent"]),
            "book_ended": len(outcome["book_end"]),
            "stayed": len(outcome["stayed"]),
            "avg_moves_in_book": round(sum(followed) / len(followed) / 2, 1) if followed else 0,
            "results": {k: _stats(v) for k, v in outcome.items()},
        },
        "lines": lines,
        "deviations": deviations,
        "surprises": surprises,
        "games": checked,
    }


def describe(report: dict) -> str:
    """Plain-language summary used by the chat coach."""
    if not report.get("enough_games"):
        return f"Not enough games for a repertoire check yet ({report['reference_games']} imported; {report['needed']} needed)."
    s = report["summary"]
    n = report["recent_games"]
    out = [
        f"Of your last {n} games, you left your usual moves first in {s['you_left']}, "
        f"opponents surprised you first in {s['opponent_left']}, your usual lines ran out in {s['book_ended']}, "
        f"and {s['stayed']} stayed in your lines for all of the first {MAX_PLY // 2} moves. "
        f"On average you stayed in your lines for {s['avg_moves_in_book']} moves."
    ]
    for d in report["deviations"][:3]:
        played = ", ".join(f"{p['san']} ({p['times']}x)" for p in d["played"])
        out.append(
            f"As {d['color']}, where you usually play {d['move_label']} ({d['usual_share_pct']}% of {d['position_games']} earlier games), "
            f"you recently played {played}."
        )
    for sp in report["surprises"][:3]:
        out.append(f"As {sp['color']}, opponents surprised you with {sp['move_label']} {sp['times']} time(s).")
    return " ".join(out)
