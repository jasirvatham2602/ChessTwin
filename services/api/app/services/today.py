"""What a returning player sees first: their streak, and at most three things worth knowing."""

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import DrillAttempt, EndgameAttempt, Game, Player, SelfPrediction, TwinGame
from . import chessprint
from .insights import get_insights
from .study import _now

MAX_INSIGHTS = 3


def streak(days: set, today) -> int:
    """Days in a row with practice, ending today, or yesterday if today isn't done yet."""
    day = today if today in days else today - timedelta(days=1)
    n = 0
    while day in days:
        n += 1
        day -= timedelta(days=1)
    return n


def practice_days(session: Session, player: Player, tz: int) -> set:
    """Local dates with a drill, a Predict Yourself position, an endgame or a finished game against a twin."""
    times: list[datetime] = list(session.scalars(select(DrillAttempt.attempted_at).where(DrillAttempt.player_id == player.id)))
    times += session.scalars(select(TwinGame.created_at).where(TwinGame.player_id == player.id))
    times += session.scalars(select(SelfPrediction.created_at).where(SelfPrediction.player_id == player.id))
    times += session.scalars(select(EndgameAttempt.created_at).where(EndgameAttempt.player_id == player.id))
    return {(t + timedelta(minutes=tz)).date() for t in times}


def _plain(card) -> str:
    """One sentence without ranges; the page it opens has the rest."""
    d = card.data or {}
    if card.dimension == "opening" and d.get("score_pct") is not None:
        return f"You score {d['score_pct']}% in {d['games']} games. Your ratings predict {d['expected_pct']}%."
    if d.get("mean") is None or d.get("rest_mean") is None:
        return card.claim
    if d.get("metric") == "mistake_rate_vs_expected":
        return f"You slip up on {d['mean']:.1f}% of moves here. Players at your rating would on {d['rest_mean']:.1f}%."
    return f"You give away {d['mean']:.1f} win-chance points per move here, against {d['rest_mean']:.1f} in your other positions."


def _finding(card) -> dict:
    base = card.dimension.removeprefix("peer_")
    value = (card.data or {}).get("value")
    out = {"kind": "strength" if card.kind == "strength" else "weakness", "title": card.label.replace(" vs. rating peers", ""), "text": _plain(card)}
    if card.dimension == "opening":
        return {**out, "to": "/games", "params": {"opening": card.data.get("name"), "color": card.data.get("color")}}
    if card.kind == "weakness" and base in ("phase", "structure", "tension", "time_pressure", "cluster"):
        return {**out, "to": "/drill", "params": {"dimension": base, "value": str(value).lower() if isinstance(value, bool) else str(value), "title": out["title"]}}
    return {**out, "to": "/profile", "params": {}}


def today(session: Session, player: Player, tz: int = 0) -> dict:
    local = (_now() + timedelta(minutes=tz)).date()
    days = practice_days(session, player, tz)
    out: list[dict] = []
    # Never start the slow first measurement from here: the ChessPrint does that when it is opened.
    games = chessprint._recent(session, player)
    print_ready = len(games) >= chessprint.MIN_GAMES and not chessprint._missing(session, games)
    if print_ready:
        evo = chessprint._evolution(session, player, games, "half")
        for c in evo.get("changes", [])[:1]:
            out.append({"kind": "change", "title": c["title"], "text": c["text"], "to": "/twin", "params": {}})
    cards = [c for c in get_insights(session, player) if c.kind in ("strength", "weakness") and c.dimension != "peer"]
    size = lambda c: abs((c.data or {}).get("diff") or (c.data or {}).get("delta_pct") or 0)  # noqa: E731
    for kind in ("weakness", "strength", "weakness"):
        pool = sorted((c for c in cards if c.kind == kind), key=lambda c: (not c.dimension.startswith("peer_"), -size(c)))
        pool = [c for c in pool if _finding(c)["title"] not in {o["title"] for o in out}]
        if pool and len(out) < MAX_INSIGHTS:
            out.append(_finding(pool[0]))
    return {"streak": streak(days, local), "done_today": local in days, "week": [(local - timedelta(days=i)) in days for i in range(6, -1, -1)], "insights": out}


FEW = 10  # games in a week before a difference is worth a sentence


def week(session: Session, player: Player, tz: int = 0) -> dict:
    """The last seven days next to the seven before. Small numbers are shown as such, not explained away."""
    from . import mistakes

    end = _now()
    out: dict = {}
    for name, hi in (("now", end), ("before", end - timedelta(days=7))):
        lo = hi - timedelta(days=7)
        games = list(session.scalars(select(Game).where(Game.player_id == player.id, Game.played_at > lo, Game.played_at <= hi)))
        rated = [g for g in games if g.expected_score is not None]
        seen = [g for g in games if g.avg_win_pct_loss is not None]
        tries = list(session.scalars(select(DrillAttempt).where(DrillAttempt.player_id == player.id, DrillAttempt.attempted_at > lo, DrillAttempt.attempted_at <= hi)))
        out[name] = {
            "games": len(games), "wins": sum(g.result == "win" for g in games), "draws": sum(g.result == "draw" for g in games), "losses": sum(g.result == "loss" for g in games),
            "score": sum(g.score for g in games), "expected": round(sum(g.expected_score for g in rated), 1) if rated and len(rated) == len(games) else None,
            "analyzed": len(seen), "loss_per_move": round(sum(g.avg_win_pct_loss for g in seen) / len(seen), 1) if seen else None,
            "drills": len(tries), "solved": sum(a.correct for a in tries),
        }
    local = (end + timedelta(minutes=tz)).date()
    days = practice_days(session, player, tz)
    out["practice_days"] = sum((local - timedelta(days=i)) in days for i in range(7))
    ids = {g for g in session.scalars(select(Game.id).where(Game.player_id == player.id, Game.played_at > end - timedelta(days=7)))}
    found: dict[str, int] = {}
    if ids:
        for (g, _), (key, _) in mistakes.named(session, player).items():
            if g in ids and key not in mistakes.CATCH_ALL:
                found[key] = found.get(key, 0) + 1
    top = max(found, key=found.get, default=None)
    out["top_mistake"] = {"key": top, "title": mistakes.CONCEPTS[top][1], "count": found[top]} if top and found[top] >= 2 else None
    a, b = out["now"], out["before"]
    if not a["games"]:
        text = "No games in the last seven days."
    else:
        text = f"{a['games']} {'game' if a['games'] == 1 else 'games'}: {a['wins']} won, {a['draws']} drawn, {a['losses']} lost."
        if a["expected"] is not None and a["games"] >= FEW:
            diff = a["score"] - a["expected"]
            text += " That is about what your ratings predict." if abs(diff) < 1.5 else f" That is {abs(diff):.1f} points {'more' if diff > 0 else 'fewer'} than your ratings predict."
        if a["analyzed"] >= FEW and b["analyzed"] >= FEW and abs(a["loss_per_move"] - b["loss_per_move"]) >= 0.5:
            text += f" You gave away {a['loss_per_move']} win-chance points per move, against {b['loss_per_move']} the week before."
        elif a["games"] < FEW:
            text += " Too few to read much into."
    out["text"] = text
    return out
