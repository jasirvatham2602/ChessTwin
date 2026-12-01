"""Tools the coach can call. Every number the coach states must come from one of these results."""

import json
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Game, Player
from . import insights as insights_svc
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
    raise ValueError(f"unknown tool {name}")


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


def player_exists(session: Session, username: str) -> Player | None:
    return session.scalar(select(Player).where(Player.username == username.lower()))
