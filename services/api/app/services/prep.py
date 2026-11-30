"""Opponent preparation: compare your repertoire with an opponent's games.

For each color you might have:
- what they play from the other side (their opening families, how often, how they score);
- your own record in those openings;
- the expected line: from the start, your most common move on your turns and their most common
  reply on theirs, until one of you has no games left in that position, which is where your
  preparation stops matching their games;
- their clear weaknesses and strengths by kind of position, to steer toward or avoid.
"""

import re

from sqlalchemy.orm import Session

from ..models import Player
from .chessmath import START_KEY
from .insights import get_insights
from .stats import Filters, openings, tree_children

MAX_PLIES = 16
MIN_MY_GAMES = 3
MIN_THEIR_GAMES = 2


def _stats(s) -> dict:
    return {
        "games": s.games,
        "score_pct": s.score_pct,
        "expected_pct": s.expected_pct,
        "delta_pct": s.delta_pct,
        "delta_ci95": s.delta_ci95,
        "confidence": s.confidence,
    }


def expected_line(session: Session, me: Player, opp: Player, my_color: str) -> dict:
    their_color = "black" if my_color == "white" else "white"
    fen = START_KEY
    steps = []
    stop_reason = None
    for ply in range(1, MAX_PLIES + 1):
        my_turn = (ply % 2 == 1) == (my_color == "white")
        who, player, color, minimum = ("you", me, my_color, MIN_MY_GAMES) if my_turn else ("them", opp, their_color, MIN_THEIR_GAMES)
        tree = tree_children(session, player.id, Filters(color=color), fen)
        if tree["games"] < minimum or not tree["children"]:
            stop_reason = (
                (
                    f"You haven't reached this position as {my_color} yet: this is where your own preparation starts."
                    if tree["games"] == 0
                    else f"You've reached this position in only {tree['games']} games as {my_color}: your preparation is thin from here."
                )
                if my_turn
                else f"They have only {tree['games']} games from this position: your preparation goes beyond their experience."
            )
            break
        top = tree["children"][0]
        note = None
        if my_turn:
            # Follow the most common of your moves that they have actually faced.
            mine = [c for c in tree["children"] if c["stats"].games >= MIN_MY_GAMES] or tree["children"][:1]
            faced = [
                c for c in mine
                if tree_children(session, opp.id, Filters(color=their_color), c["fen_after"])["games"] >= MIN_THEIR_GAMES
            ]
            if faced and faced[0] is not top:
                note = f"They have rarely or never faced your usual {top['san']} here; following {faced[0]['san']} instead."
                top = faced[0]
        alternatives = [
            {"san": c["san"], "share_pct": c["share_pct"], "games": c["stats"].games}
            for c in tree["children"]
            if c is not top
        ][:2]
        steps.append(
            {
                "ply": ply,
                "who": who,
                "san": top["san"],
                "uci": top["uci"],
                "share_pct": top["share_pct"],
                "games": top["stats"].games,
                "fen_after": top["fen_after"],
                "alternatives": alternatives,
                "note": note,
            }
        )
        fen = top["fen_after"]
    movetext = " ".join(f"{(s['ply'] + 1) // 2}. {s['san']}" if s["ply"] % 2 == 1 else s["san"] for s in steps)
    return {"steps": steps, "moves": movetext, "final_fen": f"{fen} 0 1", "stop_reason": stop_reason or "Line followed to the end of the window."}


def prep_for_color(session: Session, me: Player, opp: Player, my_color: str) -> dict:
    their_color = "black" if my_color == "white" else "white"
    theirs = openings(session, opp.id, Filters(color=their_color), group_by="family")
    total = sum(r["stats"].games for r in theirs) or 1
    mine = {r["name"]: r for r in openings(session, me.id, Filters(color=my_color), group_by="family")}
    rows = []
    for r in theirs[:6]:
        m = mine.get(r["name"])
        rows.append(
            {
                "name": r["name"],
                "eco": r["eco"],
                "their_share_pct": round(100 * r["stats"].games / total, 1),
                "their_stats": _stats(r["stats"]),
                "your_stats": _stats(m["stats"]) if m else None,
            }
        )
    return {
        "my_color": my_color,
        "their_games": total if theirs else 0,
        "their_openings": rows,
        "expected_line": expected_line(session, me, opp, my_color),
    }


def about_them(text: str) -> str:
    """Rewrite a finding written to its player ("You lose more…") as being about them."""
    text = re.sub(r"\bYou\b", "They", text)
    text = re.sub(r"\byou\b", "they", text)
    text = re.sub(r"\bYour\b", "Their", text)
    text = re.sub(r"\byour\b", "their", text)
    return text


def prepare(session: Session, me: Player, opp: Player) -> dict:
    cards = get_insights(session, opp)
    pick = lambda kind: [  # noqa: E731
        {"key": c.key, "label": c.label, "claim": about_them(c.claim)}
        for c in cards
        if c.kind == kind and c.dimension not in ("opening", "peer")
    ]
    return {
        "you": me.display_name,
        "opponent": opp.display_name,
        "as_white": prep_for_color(session, me, opp, "white"),
        "as_black": prep_for_color(session, me, opp, "black"),
        "their_weaknesses": pick("weakness"),
        "their_strengths": pick("strength"),
    }
