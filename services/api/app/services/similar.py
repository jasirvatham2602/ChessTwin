"""Two players' ChessPrints side by side, and which imported players someone's choices resemble most.

Style only: every measure is relative to what players of the same rating choose in the same positions, so a 1500 and a
grandmaster can lean the same way. Nothing here says they play equally well.
"""

from collections import Counter

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Game, Player
from . import chessprint as cp
from . import print_features as pf

STRONG = 2300  # shown as a reference player


def _sample(session: Session, player: Player) -> "cp.Sample | None":
    games = cp._recent(session, player)
    if len(games) < cp.MIN_GAMES or cp._missing(session, games):
        return None
    return cp.Sample(session, games)


def _state(session: Session, player: Player) -> dict | None:
    """Why a player has no print yet (starting the measurement if it is only a matter of time)."""
    n = len(cp._recent(session, player))
    if n < cp.MIN_GAMES:
        return {"state": "few", "games": n, "needed": cp.MIN_GAMES}
    return cp.ensure(session, player)


def _closeness(a: "cp.Sample", b: "cp.Sample") -> tuple[float, float, float]:
    """Cosine of the six leanings, with a 95% range from resampled games. 1: same direction, 0: unrelated, -1: opposite."""
    def cos(x, y):
        x, y = np.nan_to_num(x), np.nan_to_num(y)
        return (x * y).sum(-1) / np.maximum(np.linalg.norm(x, axis=-1) * np.linalg.norm(y, axis=-1), 1e-9)

    lo, hi = np.quantile(cos(a.boot, b.boot), (0.025, 0.975))
    return float(cos(a.region, b.region)), float(lo), float(hi)


def _lean(value: float) -> int:
    return 0 if not np.isfinite(value) else 1 if value > 0 else -1


def _shared(a: "cp.Sample", b: "cp.Sample") -> list[str]:
    """Habits both lean toward, strongest first."""
    rows = [(min(abs(x), abs(y)), n, x > 0) for n, x, y in zip(pf.NAMES, a.effects, b.effects, strict=True)
            if np.isfinite(x) and np.isfinite(y) and x * y > 0 and min(abs(x), abs(y)) >= cp.EMERGING]
    return [f"Both {cp.MORE[n].replace('your ', 'their ')} {'more' if up else 'less'} often than is typical" for _, n, up in sorted(rows, reverse=True)[:3]]


def similar(session: Session, player: Player) -> dict:
    waiting = _state(session, player)
    if waiting:
        return waiting
    me = _sample(session, player)
    rows, pending = [], []
    for other in session.scalars(select(Player).where(Player.user_id == player.user_id, Player.id != player.id)):
        n = session.scalar(select(func.count()).select_from(Game).where(Game.player_id == other.id))
        if n < cp.MIN_GAMES or other.username == player.username:
            continue
        them = _sample(session, other)
        ratings = [g.player_rating for g in cp._recent(session, other)[:20] if g.player_rating]
        base = {"handle": other.handle, "name": other.display_name, "games": n, "rating": int(np.median(ratings)) if ratings else None}
        base["reference"] = bool(base["rating"] and base["rating"] >= STRONG)
        if them is None:
            pending.append(base)
            continue
        score, lo, hi = _closeness(me, them)
        rows.append({**base, "closeness": round(score, 2), "range": [round(lo, 2), round(hi, 2)], "clear": lo > 0 or hi < 0, "shared": _shared(me, them)})
    rows.sort(key=lambda r: -r["closeness"])
    return {"state": "ready", "players": rows, "pending": pending}


def _openings(session: Session, player: Player, color: str) -> Counter:
    return Counter(dict(session.execute(
        select(Game.opening_family, func.count()).where(Game.player_id == player.id, Game.color == color, Game.opening_family.is_not(None)).group_by(Game.opening_family)
    ).all()))


def compare(session: Session, me: Player, other: Player) -> dict:
    for who, p in (("you", me), ("them", other)):
        waiting = _state(session, p)
        if waiting:
            return {**waiting, "who": who}
    a, b = _sample(session, me), _sample(session, other)
    mine, theirs = cp.report(session, me), cp.report(session, other)
    score, lo, hi = _closeness(a, b)
    regions = []
    for i, r in enumerate(pf.REGIONS):
        x, y = mine["regions"][r], theirs["regions"][r]
        # A lean counts only where that player's own print shows one, so the label and the headlines agree.
        la, lb = (_lean(s.region[i]) if v["evidence"] != "inconclusive" else 0 for s, v in ((a, x), (b, y)))
        kind = "shared" if la and la == lb else "opposite" if la and lb and la != lb else "different" if la or lb else "typical"
        regions.append({
            "region": r, "title": cp.TITLE[r], "kind": kind,
            "you": {"headline": x["headline"], "preference": x["preference"], "evidence": x["evidence"], "ability": x["ability"]},
            "them": {"headline": y["headline"].replace("Your ", "Their ").replace("You ", "They ").replace(" your ", " their "), "preference": y["preference"], "evidence": y["evidence"], "ability": y["ability"]},
        })
    meet = []
    for color, against in (("white", "black"), ("black", "white")):
        x, y = _openings(session, me, color), _openings(session, other, against)
        nx, ny = sum(x.values()) or 1, sum(y.values()) or 1
        for name in x.keys() & y.keys():
            meet.append({"opening": name, "your_color": color, "you": x[name], "them": y[name], "weight": (x[name] / nx) * (y[name] / ny)})
    meet.sort(key=lambda m: -m["weight"])
    return {
        "state": "ready", "name": other.display_name, "handle": other.handle, "closeness": round(score, 2), "range": [round(lo, 2), round(hi, 2)],
        "you": {k: mine[k] for k in ("archetype", "visual", "regions", "games")}, "them": {k: theirs[k] for k in ("archetype", "visual", "regions", "games")},
        "rows": regions, "shared": _shared(a, b), "meet": [{k: v for k, v in m.items() if k != "weight"} for m in meet[:6]],
    }
