"""Tools the coach can call. Every number the coach states must come from one of these results."""

import json
import re
from typing import Any

import chess
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Game, Move, Player, TwinModel
from . import insights as insights_svc
from . import mistakes
from . import repertoire
from . import stats

# Common names and abbreviations -> words that appear in Lichess opening names.
ALIASES = {
    "qgd": "queen's gambit declined",
    "qga": "queen's gambit accepted",
    "qg": "queen's gambit",
    "kid": "king's indian defense",
    "nimzo": "nimzo-indian defense",
    "ruy": "ruy lopez",
    "spanish": "ruy lopez",
    "najdorf": "sicilian defense: najdorf",
    "dragon": "sicilian defense: dragon",
    "caro": "caro-kann defense",
    "london": "london system",
    "italian": "italian game",
    "french": "french defense",
    "sicilian": "sicilian defense",
}

_STOP = set("the a an i my me do does did is are was in of to and or with how what which when why play well".split())


def normalize(text: str) -> str:
    t = text.lower().replace("’", "'")
    for k, v in ALIASES.items():
        if v in t:
            continue  # already spelled out ("French Defense", "Caro-Kann Defense")
        # Whole words only, and a hyphen counts as part of the word: "caro" must not match inside "caro-kann".
        t = re.sub(rf"(?<![\w-]){re.escape(k)}(?![\w-])", v, t)
    return t


def tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9'-]+", normalize(text)) if w not in _STOP and len(w) > 1}


TOOL_SPECS: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "get_insights",
        "description": "Search the player's verified insight cards (strengths, weaknesses, openings, time pressure, phases). Always call this first for questions about style, strengths, weaknesses or a named opening.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "What to look for, e.g. 'queen's gambit' or 'endgames' or 'weaknesses'"},
                "kind": {"type": ["string", "null"], "enum": ["strength", "weakness", "neutral", "insufficient", None]},
            },
            "required": ["query", "kind"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "get_opening_stats",
        "description": "Results by opening vs. Elo expectation, with 95% ranges and the average eval when leaving the opening.",
        "parameters": {
            "type": "object",
            "properties": {
                "name_contains": {"type": ["string", "null"], "description": "Filter by opening name, e.g. 'Queen's Gambit'"},
                "color": {"type": ["string", "null"], "enum": ["white", "black", None]},
                "group_by": {"type": "string", "enum": ["family", "variation"]},
            },
            "required": ["name_contains", "color", "group_by"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "get_summary",
        "description": "Overall results vs. expectation, by color and by time control.",
        "parameters": {
            "type": "object",
            "properties": {"color": {"type": ["string", "null"], "enum": ["white", "black", None]}},
            "required": ["color"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "get_breakdown",
        "description": "Average win-chance loss per move by kind of position, with the statistical verdict for each.",
        "parameters": {
            "type": "object",
            "properties": {"dimension": {"type": "string", "enum": ["phase", "structure", "tension", "time_pressure"]}},
            "required": ["dimension"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "get_playing_style",
        "description": (
            "The player's measured playing style (openings, first moves, pawn structures, sharpness, castling, endgames reached "
            "and how they score, time trouble) and an improvement plan: new openings that lean into tested strengths, and "
            "openings/structures/endgames to practise for tested weak spots. Use for questions about style, what to play, or how to improve."
        ),
        "parameters": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        "strict": True,
    },
    {
        "type": "function",
        "name": "get_chess_dna",
        "description": (
            "The player's ChessPrint: playing archetype, how their choices differ from players at their rating in the same positions "
            "(attack, invention, positional play, pawns, defense, simplifying), how well they do in each kind of situation, and what has "
            "changed. Use for 'what kind of player am I', 'why am I a ...', or 'how has my style changed'."
        ),
        "parameters": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        "strict": True,
    },
    {
        "type": "function",
        "name": "check_repertoire",
        "description": (
            "Compare the player's most recent games with their usual opening moves (learned from older games): "
            "where they left their own lines, where opponents surprised them, and their usual main line per color."
        ),
        "parameters": {
            "type": "object",
            "properties": {"recent": {"type": ["integer", "null"], "description": "How many recent games to check (default 30)."}},
            "required": ["recent"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "get_mistakes",
        "description": (
            "The player's mistake library: their costly moves grouped by the idea behind them (hanging pieces, ignored threats, bad captures, "
            "double attacks, trades, pawn moves, endgames...), how often they make each kind compared with their opponents, and example moves with "
            "game_id and ply. Use for 'what mistakes do I make', and to find positions to teach with."
        ),
        "parameters": {
            "type": "object",
            "properties": {"concept": {"type": ["string", "null"], "enum": [*mistakes.CONCEPTS, None], "description": "Only this kind of mistake; null for all."}},
            "required": ["concept"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "remember_goal",
        "description": (
            "Save a goal the player asks you to keep in mind for later chats, in their words ('reach 1500 by spring'). Only when they ask for it "
            "or clearly agree to it; never save your own conclusions about them, and nothing about health or private life."
        ),
        "parameters": {
            "type": "object",
            "properties": {"text": {"type": "string", "description": "One short sentence, under 200 characters"}},
            "required": ["text"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "get_learning_history",
        "description": (
            "What the player has practiced and whether it stuck: for each kind of mistake, whether they recognized it, applied it in a new position, "
            "or demonstrated it in real games since. Use before planning a lesson, and for 'am I improving at ...'."
        ),
        "parameters": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        "strict": True,
    },
    {
        "type": "function",
        "name": "find_similar_positions",
        "description": "Other positions from the player's own games with the same kind of mistake as the given one, to check whether they understood the idea. Then show one with show_board and ask=true.",
        "parameters": {
            "type": "object",
            "properties": {"game_id": {"type": "integer"}, "ply": {"type": "integer"}},
            "required": ["game_id", "ply"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "start_practice",
        "description": "Put a button under your answer that opens a practice session on one kind of the player's mistakes. Use when you recommend practicing something.",
        "parameters": {
            "type": "object",
            "properties": {"concept": {"type": "string", "enum": [*mistakes.CONCEPTS]}},
            "required": ["concept"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "look_at_position",
        "description": (
            "Look at one position: the engine's best lines, what was played, why it was a mistake, and what the player's twin would play. "
            "Give game_id and ply (the position before that move), or a FEN. Always call this before saying anything about a specific position or move."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "game_id": {"type": ["integer", "null"]},
                "ply": {"type": ["integer", "null"], "description": "1 = White's first move"},
                "fen": {"type": ["string", "null"], "description": "Instead of a game and ply"},
                "moves": {"type": ["array", "null"], "items": {"type": "string"}, "description": "Candidate moves to judge, in SAN"},
            },
            "required": ["game_id", "ply", "fen", "moves"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "show_board",
        "description": (
            "Show the player a board under your answer. Optionally draw arrows, mark squares, play a line they can step through, or ask them to "
            "find a move on it (ask=true; the app checks their move with the engine and tells them, so don't give the answer away in your text or caption). "
            "Use it whenever you discuss a concrete position. At most 3 per answer."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "game_id": {"type": ["integer", "null"]},
                "ply": {"type": ["integer", "null"], "description": "Shows the position before this move"},
                "fen": {"type": ["string", "null"], "description": "Instead of a game and ply"},
                "moves": {"type": ["array", "null"], "items": {"type": "string"}, "description": "A line from this position in SAN, up to 12 moves"},
                "arrows": {"type": ["array", "null"], "items": {"type": "string"}, "description": "From and to squares, like 'e2e4'"},
                "squares": {"type": ["array", "null"], "items": {"type": "string"}, "description": "Squares to mark, like 'f7'"},
                "caption": {"type": "string", "description": "One short sentence"},
                "ask": {"type": "boolean"},
            },
            "required": ["game_id", "ply", "fen", "moves", "arrows", "squares", "caption", "ask"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "type": "function",
        "name": "find_games",
        "description": "Find the player's games to cite as examples (newest first).",
        "parameters": {
            "type": "object",
            "properties": {
                "opening": {"type": ["string", "null"]},
                "color": {"type": ["string", "null"], "enum": ["white", "black", None]},
                "result": {"type": ["string", "null"], "enum": ["win", "draw", "loss", None]},
                "limit": {"type": ["integer", "null"]},
            },
            "required": ["opening", "color", "result", "limit"],
            "additionalProperties": False,
        },
        "strict": True,
    },
]


def _stats_dict(s: stats.ResultStats) -> dict:
    return {
        "games": s.games,
        "wins": s.wins,
        "draws": s.draws,
        "losses": s.losses,
        "score_pct": s.score_pct,
        "expected_pct": s.expected_pct,
        "delta_pct": s.delta_pct,
        "delta_ci95": s.delta_ci95,
        "confidence": s.confidence,
        "avg_rating_gap_vs_opponents": s.avg_rating_gap,
    }


def search_insights(session: Session, player: Player, query: str, kind: str | None = None, k: int = 6) -> list[dict]:
    rows = insights_svc.get_insights(session, player)
    if kind:
        rows = [r for r in rows if r.kind == kind]
    q = tokens(query)
    generic = not q or q & {"weakness", "weaknesses", "strength", "strengths", "improve", "study", "style", "overall", "best", "worst"}
    scored = []
    for r in rows:
        text = tokens(f"{r.label} {r.summary} {r.dimension}")
        score = len(q & text) * 2
        if r.kind in ("strength", "weakness"):
            score += 1 + (2 if generic else 0)
        if score:
            size = abs((r.data or {}).get("diff") or 0) + abs((r.data or {}).get("delta_pct") or 0) / 10
            scored.append((score, size, r))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    return [
        {"key": r.key, "kind": r.kind, "dimension": r.dimension, "label": r.label, "claim": r.claim, "data": r.data}
        for _, _, r in scored[:k]
    ]


def run_tool(session: Session, player: Player, name: str, args: dict) -> Any:
    if name == "get_insights":
        return search_insights(session, player, args.get("query") or "", args.get("kind"))
    if name == "get_summary":
        s = stats.summary(session, player.id, stats.Filters(color=args.get("color")))
        return {
            "overall": _stats_dict(s["overall"]),
            "by_color": {c: _stats_dict(v) for c, v in s["by_color"].items()},
            "by_speed": {c: _stats_dict(v) for c, v in s["by_speed"].items()},
            "games_with_evals": s["games_with_evals"],
            "current_rating": s["current_rating"],
            "current_rating_is_for": s["rating_speed"],
            "ratings_by_speed": s["ratings"],
        }
    if name == "get_opening_stats":
        rows = stats.openings(session, player.id, stats.Filters(color=args.get("color")), group_by=args.get("group_by") or "family")
        needle = normalize(args.get("name_contains") or "")
        out = []
        for r in rows:
            if needle and not (tokens(needle) <= tokens(r["name"]) or needle in r["name"].lower()):
                continue
            out.append(
                {
                    "name": r["name"],
                    "color": r["color"],
                    "eco": r["eco"],
                    **_stats_dict(r["stats"]),
                    "after_move_12": None
                    if not r["exit_eval"]
                    else {
                        "median_eval_pawns": round(r["exit_eval"]["median_cp"] / 100, 1),
                        "games_better": r["exit_eval"]["better"],
                        "games_equal": r["exit_eval"]["equal"],
                        "games_worse": r["exit_eval"]["worse"],
                        "games_with_eval": r["exit_eval"]["games"],
                    },
                }
            )
        return out[:12]
    if name == "get_breakdown":
        groups, baseline, n = insights_svc.analyze_moves(session, player.id)
        dim = args.get("dimension")
        return {
            "baseline_win_pct_loss_per_move": baseline,
            "analyzed_moves": n,
            "groups": [
                {
                    "label": g.label,
                    "verdict": g.kind,
                    "games": g.games,
                    "moves": g.moves,
                    "win_pct_loss_per_move": g.mean_loss,
                    "compared_with": g.compared_with,
                    "comparison_win_pct_loss_per_move": g.rest_mean_loss,
                    "difference": g.diff,
                    "ci95": g.ci95,
                }
                for g in groups
                if g.dimension == dim
            ],
        }
    if name == "find_games":
        q = stats.filtered_games(player.id, stats.Filters(color=args.get("color")))
        if args.get("opening"):
            for word in tokens(args["opening"]):
                q = q.where(Game.opening_name.ilike(f"%{word}%"))
        if args.get("result"):
            q = q.where(Game.result == args["result"])
        limit = max(1, min(int(args.get("limit") or 5), 10))
        games = session.scalars(q.order_by(Game.played_at.desc()).limit(limit))
        return [
            {
                "game_id": g.id,
                "date": g.played_at.date().isoformat(),
                "color": g.color,
                "result": g.result,
                "opponent": g.opp_name,
                "opponent_rating": g.opp_rating,
                "opening": g.opening_name,
                "url": g.url,
            }
            for g in games
        ]
    if name == "check_repertoire":
        return repertoire_for_chat(repertoire.check(session, player, int(args.get("recent") or repertoire.DEFAULT_RECENT)))
    if name == "get_playing_style":
        from . import style as style_svc  # imported here: style uses chat helpers

        f = style_svc.facts(session, player)
        return {"style": f, "plan": style_svc.plan(session, player, f)}
    if name == "get_chess_dna":
        from . import chessprint

        r = chessprint.report(session, player)
        if r["state"] != "ready":
            return {"unavailable": "The ChessPrint isn't ready yet.", **r}
        return {
            "archetype": r["archetype"], "games": r["games"], "note": "preference 0.5 = typical for the rating; ability is win-chance points per move better (+) or worse (-) than opponents, relative to the player's overall level",
            "regions": {k: {x: v[x] for x in ("title", "headline", "text", "preference", "evidence", "ability")} for k, v in r["regions"].items()},
            "changes": r["evolution"].get("changes", []), "compared_periods": {k: r["evolution"].get(k) for k in ("then", "now", "reason")},
        }
    if name == "get_mistakes":
        lib = mistakes.library(session, player)
        rows = [c for c in lib["concepts"] if not args.get("concept") or c["key"] == args["concept"]]
        return {
            "analyzed_games": lib["games"], "mistakes": lib["mistakes"],
            "note": "a mistake gives away 10 or more win-chance points; rates are per 100 moves; compared_with_opponents is 'unclear' unless the difference passed the statistical check",
            "concepts": [
                {"key": c["key"], "title": c["title"], "what": c["what"], "advice": c["advice"], "count": c["count"], "avg_win_chance_lost": c["avg_loss"],
                 "per_100_moves": c["rate"], "opponents_per_100_moves": c["opponents"], "compared_with_opponents": c["verdict"],
                 "examples": c["examples"][: 3 if args.get("concept") else 1]}
                for c in rows
            ],
        }
    if name == "remember_goal":
        from . import goals

        return {"saved": goals.add(session, player, str(args.get("text") or ""))["text"]}
    if name == "get_learning_history":
        from . import learning

        return {"note": "recognized: solved one of their own positions; applied: solved a different one at the first try; demonstrated: statistically fewer of them in games since", "practiced": learning.stages(session, player)}
    if name == "find_similar_positions":
        return similar_positions(session, player, int(args["game_id"]), int(args["ply"]))
    if name == "start_practice":
        key = args.get("concept")
        n = sum(k == key for k, _ in mistakes.named(session, player).values())
        if not n:
            raise ValueError("the player has no mistakes of this kind in analyzed games")
        return {"positions": n, "practice": {"concept": key, "title": mistakes.CONCEPTS[key][1], "positions": n}}
    if name == "look_at_position":
        return look_at(session, player, args)
    if name == "show_board":
        return {"shown": True, "board": make_board(session, player, args)}
    raise ValueError(f"unknown tool {name}")


def _position(session: Session, player: Player, args: dict) -> tuple[chess.Board, Game | None, Move | None]:
    """The position a tool call points at: before a move of one of the player's games, or a FEN."""
    from .look import board_from

    if args.get("game_id") is not None:
        game = session.get(Game, args["game_id"])
        if game is None or game.player_id != player.id:
            raise ValueError("no such game")
        move = session.scalar(select(Move).where(Move.game_id == game.id, Move.ply == (args.get("ply") or 1)))
        if move is None:
            raise ValueError("that game has no such ply")
        return chess.Board(f"{move.fen_before} 0 {(move.ply + 1) // 2}"), game, move
    if args.get("fen"):
        return board_from(args["fen"]), None, None
    raise ValueError("give a game_id and ply, or a fen")


def look_at(session: Session, player: Player, args: dict) -> dict:
    from . import look, twin

    board, game, move = _position(session, player, args)
    out: dict[str, Any] = {"fen": board.fen(), "to_move": "White" if board.turn else "Black"}
    if game is not None:
        out |= {"game_id": game.id, "ply": move.ply, "opponent": game.opp_name, "date": game.played_at.date().isoformat(), "player_color": game.color,
                "played": move.san, "played_by": "the player" if move.by_player else "the opponent", "win_chance_lost": round(move.win_pct_loss, 1) if move.win_pct_loss is not None else None}
        out["why_it_was_a_mistake"] = mistakes.explain(session, player, game.id, move.ply)
        if move.best_uci:
            out["better_move"] = board.san(chess.Move.from_uci(move.best_uci))
    model = session.scalar(select(TwinModel).where(TwinModel.player_id == player.id)) if twin.policy_available() else None
    if model is not None and not board.is_game_over():
        out["twin_would_play"] = [{"move": m["san"], "pct": m["pct"]} for m in twin.predict(model, board.fen(), model.rating)["moves"][:3]]
    session.commit()  # no open connection while the engine thinks
    try:
        ucis = [board.parse_san(s).uci() for s in (args.get("moves") or [])[:4]]
        r = look.look(board.fen(), ucis, lines=3)
        out["engine"] = {"evals": "in pawns, plus is good for White", "lines": [{"move": x["san"], "eval": x["eval"], "line": x["line"]} for x in r["lines"]]}
        out["judged"] = [{"move": x["san"], "eval": x["eval"], "win_chance_lost": x["loss"], "line": x["line"]} for x in r["moves"].values()]
    except look.EngineUnavailable:
        out["engine"] = "not available on this server"
    return out


def similar_positions(session: Session, player: Player, game_id: int, ply: int) -> dict:
    from . import study

    names = mistakes.named(session, player)
    if (game_id, ply) not in names:
        raise ValueError("that move isn't one of the player's mistakes")
    key = names[(game_id, ply)][0]
    rows = [d for d in study.drills(session, player, "concept", key, limit=6) if d["game_id"] != game_id][:3]
    return {"kind": mistakes.CONCEPTS[key][1], "positions": [{k: d[k] for k in ("game_id", "ply", "color", "opponent", "date", "opening", "played_san", "best_san")} for d in rows]}


_SQUARE = re.compile(r"^[a-h][1-8]$")


def make_board(session: Session, player: Player, args: dict) -> dict:
    """A board for the chat. Everything on it is checked here, so a made-up move or square never reaches the screen."""
    board, game, move = _position(session, player, args)
    line, b = [], board.copy(stack=False)
    for san in (args.get("moves") or [])[:12]:
        m = b.parse_san(san)
        label = f"{b.fullmove_number}{'.' if b.turn else '...'} {b.san(m)}"
        b.push(m)
        line.append({"san": label, "uci": m.uci(), "fen": b.fen()})
    arrows = [a.lower() for a in (args.get("arrows") or [])[:6]]
    squares = [s.lower() for s in (args.get("squares") or [])[:8]]
    bad = [a for a in arrows if not (len(a) == 4 and _SQUARE.match(a[:2]) and _SQUARE.match(a[2:]) and a[:2] != a[2:])] + [s for s in squares if not _SQUARE.match(s)]
    if bad:
        raise ValueError(f"not squares on the board: {bad}")
    ask = bool(args.get("ask")) and not board.is_game_over()
    if ask and (line or arrows):
        raise ValueError("a board that asks for a move can't also show a line or arrows: that gives the answer away")
    return {
        "fen": board.fen(), "color": game.color if game is not None and not ask else "white" if board.turn else "black", "caption": str(args.get("caption") or "")[:300],
        "arrows": arrows, "squares": squares, "line": line, "ask": ask, "game_id": game.id if game is not None else None, "ply": move.ply if move is not None else None,
    }


def repertoire_for_chat(r: dict) -> dict:
    """The repertoire report trimmed to what the coach needs (no board positions or per-game rows)."""
    if not r["enough_games"]:
        return r
    return {
        "recent_games": r["recent_games"],
        "earlier_games_used_for_the_book": r["reference_games"],
        "summary": {k: v for k, v in r["summary"].items() if k != "results"},
        "usual_lines": {c: v["text"] for c, v in r["lines"].items()},
        "your_deviations": [
            {
                "color": d["color"],
                "position_reached_at": d["move_label"],
                "usual_move": d["usual_san"],
                "usual_share_pct": d["usual_share_pct"],
                "earlier_games_in_position": d["position_games"],
                "played_instead": d["played"],
                "recent_results": d["recent_results"],
                "avg_win_pct_loss_of_deviation": d["avg_win_pct_loss"],
                "earlier_score_pct_with_usual_move": d["usual_stats"]["score_pct"],
                "earlier_score_pct_with_other_moves": (d["other_stats"] or {}).get("score_pct"),
                "game_ids": d["game_ids"][:3],
                "ply": d["ply"],
            }
            for d in r["deviations"][:6]
        ],
        "opponent_surprises": [
            {"color": sp["color"], "move": sp["move_label"], "times": sp["times"], "game_ids": sp["game_ids"][:3], "ply": sp["ply"]}
            for sp in r["surprises"][:6]
        ],
    }


def dumps(x: Any) -> str:
    return json.dumps(x, default=str, ensure_ascii=False)
