"""Playing-style report and improvement plan for the Chess twin page.

1. `facts`: measurable habits from the player's own moves (openings, pawn structures, sharpness,
   castling, endgames reached and how they go, time trouble).
2. `plan`: new openings that lead to positions the player already handles well (lean into
   strengths), and openings, structures and endgames to practise (work on weak spots), from a small
   curated catalog matched against the tested findings on the Profile.
3. `write`: a plain-language report. With an OpenAI key the model writes it from the facts and every
   number is checked against them; otherwise a deterministic writer produces the same sections.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

import chess
import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Game, Move, Player
from .chat import _output_text, unverified_numbers
from .insights import get_insights
from .stats import Filters, openings

STRUCT_LABEL = {"closed": "closed centers", "semi_open": "semi-open centers", "open": "open centers", "opposite_castling": "opposite-side castling"}
TENSION_LABEL = {"calm": "calm positions", "balanced": "positions with some tension", "sharp": "sharp, forcing positions"}

# A small catalog of mainstream openings and the positions they lead to.
# side: who chooses it; after: the first move(s) it requires; matches: names that mean the player already plays it.
CATALOG: list[dict[str, Any]] = [
    # White after 1.e4
    {"name": "Scotch Game", "side": "white", "after": "e4", "moves": "1. e4 e5 2. Nf3 Nc6 3. d4", "structure": "open", "tension": "sharp", "matches": ["Scotch"], "why": "opens the center early for quick piece play"},
    {"name": "Italian Game (slow, with c3 and d3)", "side": "white", "after": "e4", "moves": "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. c3 Nf6 5. d3", "structure": "semi_open", "tension": "calm", "matches": ["Italian", "Giuoco"], "why": "a slow build-up with long maneuvering plans"},
    {"name": "Open Sicilian", "side": "white", "after": "e4", "moves": "1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4", "structure": "open", "tension": "sharp", "matches": ["Sicilian Defense: Open", "Najdorf", "Dragon", "Scheveningen", "Classical Variation"], "why": "the sharpest answer to the Sicilian, with attacks on both wings"},
    {"name": "Alapin Sicilian", "side": "white", "after": "e4", "moves": "1. e4 c5 2. c3", "structure": "semi_open", "tension": "calm", "matches": ["Alapin"], "why": "avoids heavy theory and gives a simple, solid center"},
    {"name": "Advance French", "side": "white", "after": "e4", "moves": "1. e4 e6 2. d4 d5 3. e5", "structure": "closed", "tension": "balanced", "matches": ["French Defense: Advance"], "why": "grabs space and locks the center"},
    {"name": "Advance Caro-Kann", "side": "white", "after": "e4", "moves": "1. e4 c6 2. d4 d5 3. e5", "structure": "closed", "tension": "balanced", "matches": ["Caro-Kann Defense: Advance"], "why": "space and a locked center against a solid defense"},
    # White after 1.d4
    {"name": "London System", "side": "white", "after": "d4", "moves": "1. d4 d5 2. Bf4 Nf6 3. e3", "structure": "semi_open", "tension": "calm", "matches": ["London"], "why": "the same solid setup against almost anything"},
    {"name": "Queen's Gambit Exchange", "side": "white", "after": "d4", "moves": "1. d4 d5 2. c4 e6 3. Nc3 Nf6 4. cxd5 exd5", "structure": "semi_open", "tension": "calm", "matches": ["Exchange Variation"], "why": "a clear plan (the minority attack) in a stable structure"},
    {"name": "Catalan", "side": "white", "after": "d4", "moves": "1. d4 Nf6 2. c4 e6 3. g3 d5 4. Bg2", "structure": "semi_open", "tension": "calm", "matches": ["Catalan"], "why": "long-term pressure on the long diagonal"},
    {"name": "Sämisch against the King's Indian", "side": "white", "after": "d4", "moves": "1. d4 Nf6 2. c4 g6 3. Nc3 Bg7 4. e4 d6 5. f3", "structure": "closed", "tension": "sharp", "matches": ["Sämisch", "Samisch"], "why": "a closed center with attacks on opposite wings"},
    {"name": "Jobava London", "side": "white", "after": "d4", "moves": "1. d4 d5 2. Nc3 Nf6 3. Bf4", "structure": "opposite_castling", "tension": "sharp", "matches": ["Jobava", "Rapport"], "why": "a London with early threats and castling on opposite sides"},
    # Black against 1.e4
    {"name": "Najdorf Sicilian", "side": "black", "against": "e4", "moves": "1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 a6", "structure": "open", "tension": "sharp", "matches": ["Najdorf"], "why": "fights for the win with dynamic, unbalanced play"},
    {"name": "Dragon Sicilian", "side": "black", "against": "e4", "moves": "1. e4 c5 2. Nf3 d6 3. d4 cxd4 4. Nxd4 Nf6 5. Nc3 g6", "structure": "opposite_castling", "tension": "sharp", "matches": ["Dragon"], "why": "a race between attacks on opposite wings"},
    {"name": "Caro-Kann Defense", "side": "black", "against": "e4", "moves": "1. e4 c6 2. d4 d5", "structure": "semi_open", "tension": "calm", "matches": ["Caro-Kann"], "why": "solid structure with few early risks"},
    {"name": "French Defense", "side": "black", "against": "e4", "moves": "1. e4 e6 2. d4 d5", "structure": "closed", "tension": "balanced", "matches": ["French"], "why": "a closed center with clear pawn-break plans (...c5, ...f6)"},
    {"name": "Petrov Defense", "side": "black", "against": "e4", "moves": "1. e4 e5 2. Nf3 Nf6", "structure": "open", "tension": "calm", "matches": ["Petrov", "Russian Game"], "why": "symmetrical, solid open positions"},
    {"name": "Scandinavian Defense", "side": "black", "against": "e4", "moves": "1. e4 d5 2. exd5 Qxd5", "structure": "open", "tension": "balanced", "matches": ["Scandinavian"], "why": "takes the game into your territory from move one"},
    {"name": "Pirc Defense", "side": "black", "against": "e4", "moves": "1. e4 d6 2. d4 Nf6 3. Nc3 g6", "structure": "semi_open", "tension": "sharp", "matches": ["Pirc", "Modern"], "why": "lets White build a center, then strikes at it"},
    # Black against 1.d4
    {"name": "Queen's Gambit Declined", "side": "black", "against": "d4", "moves": "1. d4 d5 2. c4 e6 3. Nc3 Nf6", "structure": "semi_open", "tension": "calm", "matches": ["Queen's Gambit Declined"], "why": "classical, solid development"},
    {"name": "Slav Defense", "side": "black", "against": "d4", "moves": "1. d4 d5 2. c4 c6", "structure": "semi_open", "tension": "calm", "matches": ["Slav"], "why": "keeps the light-squared bishop active in a solid setup"},
    {"name": "King's Indian Defense", "side": "black", "against": "d4", "moves": "1. d4 Nf6 2. c4 g6 3. Nc3 Bg7 4. e4 d6", "structure": "closed", "tension": "sharp", "matches": ["King's Indian"], "why": "closed center, then a kingside attack"},
    {"name": "Nimzo-Indian Defense", "side": "black", "against": "d4", "moves": "1. d4 Nf6 2. c4 e6 3. Nc3 Bb4", "structure": "semi_open", "tension": "balanced", "matches": ["Nimzo"], "why": "flexible play against White's pawn structure"},
    {"name": "Bogo-Indian Defense", "side": "black", "against": "d4", "moves": "1. d4 Nf6 2. c4 e6 3. Nf3 Bb4+", "structure": "semi_open", "tension": "calm", "matches": ["Bogo"], "why": "easy development with few forcing lines to learn"},
    {"name": "Grünfeld Defense", "side": "black", "against": "d4", "moves": "1. d4 Nf6 2. c4 g6 3. Nc3 d5", "structure": "open", "tension": "sharp", "matches": ["Grünfeld", "Gruenfeld"], "why": "attacks White's big center with pieces"},
    {"name": "Dutch Defense", "side": "black", "against": "d4", "moves": "1. d4 f5", "structure": "closed", "tension": "sharp", "matches": ["Dutch"], "why": "unbalanced play with kingside chances"},
]

ENDGAME_TIPS = {
    "Rook endgames": "the Lucena and Philidor positions, and keeping your rook active behind passed pawns",
    "Pawn endgames": "opposition, outside passed pawns and counting races",
    "Minor-piece endgames": "good vs. bad bishops, and knights against pawns on both wings",
    "Rook and minor piece": "activating the king early and trading into favorable rook endgames",
    "Endgames with queens": "perpetual-check defenses, king safety and escorting a passed pawn with the queen",
}


def endgame_type(board: chess.Board) -> str:
    pieces = [p.piece_type for p in board.piece_map().values() if p.piece_type not in (chess.KING, chess.PAWN)]
    if chess.QUEEN in pieces:
        return "Endgames with queens"
    rooks = chess.ROOK in pieces
    minors = any(p in (chess.BISHOP, chess.KNIGHT) for p in pieces)
    if rooks and minors:
        return "Rook and minor piece"
    if rooks:
        return "Rook endgames"
    if minors:
        return "Minor-piece endgames"
    return "Pawn endgames"


def _pct(n: int, d: int) -> float:
    return round(100 * n / d, 1) if d else 0.0


def facts(session: Session, player: Player) -> dict:
    games = list(session.scalars(select(Game).where(Game.player_id == player.id)))
    moves = session.scalars(select(Move).join(Game).where(Game.player_id == player.id).order_by(Move.game_id, Move.ply)).all()
    by_game: dict[int, list[Move]] = defaultdict(list)
    for m in moves:
        by_game[m.game_id].append(m)

    n_games = len(games)
    score = lambda gs: round(100 * sum(g.score for g in gs) / len(gs), 1) if gs else None

    # First moves.
    first_white = Counter(by_game[g.id][0].san for g in games if g.color == "white" and by_game[g.id])
    vs = {"e4": Counter(), "d4": Counter()}
    for g in games:
        ms = by_game[g.id]
        if g.color == "black" and len(ms) >= 2 and ms[0].san in vs:
            vs[ms[0].san][ms[1].san] += 1

    # Positions the player moved in.
    mine = [m for m in moves if m.by_player]
    struct = Counter(m.structure for m in mine if m.structure and m.structure != "endgame")
    tension = Counter(m.tension for m in mine if m.tension)
    checks = sum("+" in m.san or "#" in m.san for m in mine)
    captures = sum("x" in m.san for m in mine)
    loss_by_struct = defaultdict(list)
    for m in mine:
        if m.structure and m.structure != "endgame" and m.win_pct_loss is not None:
            loss_by_struct[m.structure].append(m.win_pct_loss)

    # Castling.
    castle_q = Counter()
    for g in games:
        sans = [m.san.rstrip("+#") for m in by_game[g.id] if m.by_player]
        castle_q["queenside" if "O-O-O" in sans else "kingside" if "O-O" in sans else "none"] += 1

    # Queen trades before move 20 and endgames reached.
    early_queen_trade = 0
    endgames: dict[str, list[Game]] = defaultdict(list)
    eg_loss: dict[str, list[float]] = defaultdict(list)
    for g in games:
        ms = by_game[g.id]
        reached = None
        for m in ms:
            if m.phase == "endgame" and reached is None:
                try:
                    reached = endgame_type(chess.Board(m.fen_before))
                except ValueError:
                    reached = None
                if reached:
                    endgames[reached].append(g)
            if reached and m.by_player and m.win_pct_loss is not None:
                eg_loss[reached].append(m.win_pct_loss)
        board_q = [m for m in ms if m.ply <= 40]
        if board_q:
            try:
                b = chess.Board(board_q[-1].fen_after)
                if not b.pieces(chess.QUEEN, chess.WHITE) and not b.pieces(chess.QUEEN, chess.BLACK):
                    early_queen_trade += 1
            except ValueError:
                pass

    time_trouble = [g for g in games if any(m.time_pressure for m in by_game[g.id] if m.by_player)]
    lengths = [len(by_game[g.id]) // 2 for g in games if by_game[g.id]]
    top = lambda c, k=3: [{"move": m, "games": n, "pct": _pct(n, sum(c.values()))} for m, n in c.most_common(k)]

    fam = openings(session, player.id, Filters(), group_by="family", min_games=3)
    by_color = {c: sorted([o for o in fam if o["color"] == c], key=lambda o: -o["stats"].games)[:4] for c in ("white", "black")}

    return {
        "player": player.display_name,
        "games": n_games,
        "analyzed_moves": sum(1 for m in mine if m.win_pct_loss is not None),
        "score_pct": score(games),
        "openings": {
            c: [
                {"name": o["name"], "games": o["stats"].games, "share_pct": _pct(o["stats"].games, sum(1 for g in games if g.color == c)),
                 "score_pct": o["stats"].score_pct, "expected_pct": o["stats"].expected_pct}
                for o in rows
            ]
            for c, rows in by_color.items()
        },
        "first_move_as_white": top(first_white),
        "reply_to_e4": top(vs["e4"]),
        "reply_to_d4": top(vs["d4"]),
        "structures": [
            {"structure": k, "label": STRUCT_LABEL.get(k, k), "share_pct": _pct(n, sum(struct.values())),
             "loss_per_move": round(sum(loss_by_struct[k]) / len(loss_by_struct[k]), 1) if loss_by_struct[k] else None}
            for k, n in struct.most_common()
        ],
        "tension": [{"tension": k, "label": TENSION_LABEL.get(k, k), "share_pct": _pct(n, sum(tension.values()))} for k, n in tension.most_common()],
        "checks_pct": _pct(checks, len(mine)),
        "captures_pct": _pct(captures, len(mine)),
        "castling": {k: _pct(v, n_games) for k, v in castle_q.items()},
        "early_queen_trade_pct": _pct(early_queen_trade, n_games),
        "endgame_reached_pct": _pct(sum(len(v) for v in endgames.values()), n_games),
        "endgames": sorted(
            [
                {"type": k, "games": len(v), "score_pct": score(v), "loss_per_move": round(sum(eg_loss[k]) / len(eg_loss[k]), 1) if eg_loss[k] else None}
                for k, v in endgames.items()
            ],
            key=lambda e: -e["games"],
        ),
        "time_trouble_pct": _pct(len(time_trouble), n_games),
        "time_trouble_score_pct": score(time_trouble),
        "avg_game_moves": round(sum(lengths) / len(lengths)) if lengths else None,
        "draw_pct": _pct(sum(g.result == "draw" for g in games), n_games),
    }


def _verdicts(session: Session, player: Player) -> dict[str, dict[str, str]]:
    """Tested strength/weakness by structure, tension, phase and time pressure (peer comparison preferred)."""
    out: dict[str, dict[str, str]] = defaultdict(dict)
    cards = get_insights(session, player)
    for c in sorted(cards, key=lambda c: not c.dimension.startswith("peer_")):  # peer cards first
        dim = c.dimension.removeprefix("peer_")
        if dim not in ("structure", "tension", "phase", "time_pressure") or c.kind not in ("strength", "weakness"):
            continue
        value = str(c.data.get("value")).lower()
        out[dim].setdefault(value, c.kind)
    return out


def plan(session: Session, player: Player, f: dict) -> dict:
    v = _verdicts(session, player)
    strong_struct = {k for k, kind in v["structure"].items() if kind == "strength"}
    weak_struct = {k for k, kind in v["structure"].items() if kind == "weakness"}
    strong_tension = {k for k, kind in v["tension"].items() if kind == "strength"}
    weak_tension = {k for k, kind in v["tension"].items() if kind == "weakness"}
    tested = bool(strong_struct or weak_struct or strong_tension or weak_tension)
    if not tested:
        # No statistically tested findings yet (often: few games with engine analysis). Fall back to the
        # player's own numbers: the structure where they lose least / most win chance per move.
        rows = [x for x in f["structures"] if x["loss_per_move"] is not None and x["share_pct"] >= 10 and x["structure"] in STRUCT_LABEL]
        if len(rows) >= 2:
            best, worst = min(rows, key=lambda x: x["loss_per_move"]), max(rows, key=lambda x: x["loss_per_move"])
            if worst["loss_per_move"] - best["loss_per_move"] >= 0.5:
                strong_struct, weak_struct = {best["structure"]}, {worst["structure"]}

    played = {r["name"] for c in f["openings"].values() for r in c}
    variations = {o["name"] for o in openings(session, player.id, Filters(), group_by="variation", min_games=2)}
    names = played | variations

    def already(o):
        return any(m.lower() in n.lower() for m in o["matches"] for n in names)

    first = f["first_move_as_white"][0]["move"] if f["first_move_as_white"] else None

    def fits(o):
        if o["side"] == "white" and first in ("e4", "d4") and o["after"] != first:
            return False
        return True

    def reasons(o, good: bool) -> list[str]:
        r = []
        if (o["structure"] in strong_struct) == good and o["structure"] in (strong_struct if good else weak_struct):
            r.append(f"it leads to {STRUCT_LABEL[o['structure']]}, where you {('already play well' if tested else 'lose the least win chance per move') if good else 'lose the most'}")
        if o["tension"] in (strong_tension if good else weak_tension):
            r.append(f"its games are {TENSION_LABEL[o['tension']]}, {'a strength of yours' if good else 'a weak spot to train'}")
        return r

    lean, train = [], []
    for side in ("white", "black"):
        cands = [o for o in CATALOG if o["side"] == side and fits(o) and not already(o)]
        scored = sorted(cands, key=lambda o: -len(reasons(o, True)))
        for o in [o for o in scored if reasons(o, True)][:2]:
            lean.append({**{k: o[k] for k in ("name", "side", "moves", "structure", "tension", "why")}, "reasons": reasons(o, True)})
        weak = [o for o in cands if reasons(o, False)]
        for o in weak[:1]:
            train.append({**{k: o[k] for k in ("name", "side", "moves", "structure", "tension", "why")}, "reasons": reasons(o, False)})

    focus = []
    for k in weak_struct if tested else ():
        focus.append({"kind": "structure", "title": f"Positions with {STRUCT_LABEL.get(k, k)}", "detail": "You lose more win chance here than players at your rating.",
                      "drills": {"dimension": "structure", "value": k}})
    for k in weak_tension:
        focus.append({"kind": "tension", "title": TENSION_LABEL.get(k, k).capitalize(), "detail": "A tested weak spot on your Profile.", "drills": {"dimension": "tension", "value": k}})
    if v["time_pressure"].get("true") == "weakness":
        focus.append({"kind": "time", "title": "Time trouble", "detail": f"You get into time trouble in {f['time_trouble_pct']}% of games. Practice faster decisions in familiar positions and keep a reserve for the endgame.",
                      "drills": {"dimension": "time_pressure", "value": "true"}})
    if v["phase"].get("endgame") == "weakness" or v["phase"].get("opening") == "weakness":
        ph = "endgame" if v["phase"].get("endgame") == "weakness" else "opening"
        focus.append({"kind": "phase", "title": f"The {ph}", "detail": f"Your moves in the {ph} cost more than players at your rating would lose.", "drills": {"dimension": "phase", "value": ph}})
    eg = [e for e in f["endgames"] if e["games"] >= 5 and e["score_pct"] is not None]
    if eg:
        worst = min(eg, key=lambda e: e["score_pct"])
        if worst["score_pct"] < (f["score_pct"] or 50) - 5:
            focus.append({"kind": "endgame", "title": worst["type"], "detail": f"You score {worst['score_pct']}% in {worst['games']} games that reached them. Study {ENDGAME_TIPS.get(worst['type'], 'the key positions')}.", "drills": None})
    if not tested and weak_struct:
        k = next(iter(weak_struct))
        focus.insert(0, {"kind": "structure", "title": f"Positions with {STRUCT_LABEL.get(k, k)}",
                         "detail": "Where you lose the most win chance per move in your analyzed games (not yet a tested finding: analyze more games to confirm).",
                         "drills": {"dimension": "structure", "value": k}})
    return {"tested": tested, "lean_into_strengths": lean, "train_weaknesses": train, "focus": focus,
            "strengths": sorted([STRUCT_LABEL.get(k, k) for k in strong_struct] + [TENSION_LABEL.get(k, k) for k in strong_tension]),
            "weaknesses": sorted([STRUCT_LABEL.get(k, k) for k in weak_struct] + [TENSION_LABEL.get(k, k) for k in weak_tension])}


# ------------------------------------------------------------------------------------------ writing
INSTRUCTIONS = """You are a chess coach describing a player's style from measured facts about their games.
Write in plain, friendly English for a club player who is not a statistician. Use these sections with
markdown headings: "## Your style in a sentence", "## Openings", "## Pawn structures and sharpness",
"## Endgames", "## How to improve" (with two short lists: "Lean into your strengths" and "Work on your
weak spots"). Use ONLY numbers that appear in the facts; never invent statistics, ratings or game
counts. Mention suggested openings by the names given. Keep it under 350 words."""


def _offline(f: dict, p: dict, twin: dict | None) -> str:
    out = []
    sharp = next((t["share_pct"] for t in f["tension"] if t["tension"] == "sharp"), 0)
    calm = next((t["share_pct"] for t in f["tension"] if t["tension"] == "calm"), 0)
    char = "a tactical, sharp player" if sharp >= 30 else "a calm, positional player" if calm >= 45 else "a balanced player"
    main_struct = f["structures"][0]["label"] if f["structures"] else "varied structures"
    out.append(f"## Your style in a sentence\nYou play like {char} who spends most of the game in {main_struct}, "
               f"scoring {f['score_pct']}% over {f['games']} games.")
    o = []
    if f["first_move_as_white"]:
        fm = f["first_move_as_white"][0]
        o.append(f"As White you open with 1.{fm['move']} in {fm['pct']}% of games.")
    for color in ("white", "black"):
        rows = f["openings"][color][:2]
        if rows:
            o.append(f"As {color} your main openings are " + " and ".join(f"the {r['name']} ({r['games']} games, {r['score_pct']}% score)" for r in rows) + ".")
    if f["reply_to_e4"]:
        o.append(f"Against 1.e4 you usually answer 1...{f['reply_to_e4'][0]['move']} ({f['reply_to_e4'][0]['pct']}%).")
    if f["reply_to_d4"]:
        o.append(f"Against 1.d4 you usually answer 1...{f['reply_to_d4'][0]['move']} ({f['reply_to_d4'][0]['pct']}%).")
    out.append("## Openings\n" + " ".join(o))
    s = [f"{x['label'].capitalize()}: {x['share_pct']}% of your moves" + (f", {x['loss_per_move']} win-chance points lost per move" if x["loss_per_move"] is not None else "") for x in f["structures"][:3]]
    out.append("## Pawn structures and sharpness\n" + "; ".join(s) + f". {sharp}% of your moves come in sharp, forcing positions and {calm}% in calm ones. "
               f"{f['captures_pct']}% of your moves are captures and {f['checks_pct']}% give check. You castle kingside in {f['castling'].get('kingside', 0)}% of games"
               f" and queenside in {f['castling'].get('queenside', 0)}%; queens come off before move 20 in {f['early_queen_trade_pct']}%.")
    e = [f"{x['type']} ({x['games']} games, {x['score_pct']}% score)" for x in f["endgames"][:3]]
    out.append(f"## Endgames\n{f['endgame_reached_pct']}% of your games reach an endgame. " + (("The ones you reach most: " + ", ".join(e) + ".") if e else ""))
    imp = ["## How to improve", "**Lean into your strengths**"]
    imp += [f"- Try the {x['name']} ({x['moves']}): {x['why']}; {'; '.join(x['reasons'])}." for x in p["lean_into_strengths"]] or ["- Keep playing the openings that already score well for you."]
    imp.append("**Work on your weak spots**")
    weak = [f"- {x['title']}: {x['detail']}" for x in p["focus"]]
    weak += [f"- For practice, play some games with the {x['name']} ({x['moves']}): {'; '.join(x['reasons'])}." for x in p["train_weaknesses"]]
    imp += weak or ["- No weak spots found yet: analyze more of your games with Stockfish to see where to focus."]
    out.append("\n".join(imp))
    if twin and twin.get("traits"):
        more = [f"{t['label'].lower()} {t['factor']}x as often" for t in twin["traits"] if t["factor"] >= 1][:3]
        less = [t["label"].lower() for t in twin["traits"] if t["factor"] < 1][:2]
        sentence = f"## What your Chess twin learned\nCompared with a typical {twin.get('rating', '')} player in the same positions, you choose " + ", ".join(more)
        if less:
            sentence += f", and less often: {', '.join(less)}"
        out.append(sentence + ".")
    if twin and twin.get("signature"):
        sig = twin["signature"][0]
        out.append(f"One of your signature choices: {sig['san']}, played {sig['times']} times in the same position, where a typical player at your rating would pick {sig['generic_choice']}.")
    return "\n\n".join(out)


def write(f: dict, p: dict, twin: dict | None) -> dict:
    """The report text, by the AI model when configured (numbers checked), else the offline writer."""
    offline = _offline(f, p, twin)
    if not settings.openai_api_key:
        return {"text": offline, "mode": "offline", "unverified_numbers": []}
    facts_payload = {"facts": f, "plan": p, "twin": twin}
    try:
        import json

        with httpx.Client(base_url=settings.openai_base_url, headers={"Authorization": f"Bearer {settings.openai_api_key}"}, timeout=60) as client:
            r = client.post("/responses", json={"model": settings.openai_model, "instructions": INSTRUCTIONS, "input": json.dumps(facts_payload)})
            r.raise_for_status()
            text = _output_text(r.json())
        bad = unverified_numbers(text, [facts_payload])
        if bad:  # don't show invented numbers: fall back to the offline writer
            return {"text": offline, "mode": "offline", "unverified_numbers": [], "note": "The AI draft used numbers not in your statistics, so the offline report is shown."}
        return {"text": text, "mode": "llm", "unverified_numbers": []}
    except Exception as exc:  # noqa: BLE001 - network or API error: still show a report
        return {"text": offline, "mode": "offline", "unverified_numbers": [], "note": f"AI writer unavailable ({type(exc).__name__})."}


def report(session: Session, player: Player, twin_metrics: dict | None) -> dict:
    f = facts(session, player)
    p = plan(session, player, f)
    session.commit()  # give the database connection back while the report is written
    return {"facts": f, "plan": p, "report": write(f, p, twin_metrics)}
