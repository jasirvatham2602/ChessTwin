"""Held-out check: do the findings predict the player's future games?

Findings are computed from the player's older games only (by date), then re-measured on their
newest games, which the analysis never saw. A finding "holds up" if the newer games show a
difference in the same direction. Under pure noise about half would, so the share that holds
up, and how far above one half it is, measures whether the method finds real patterns.

Baseline: the same check for every kind of position with enough moves, taking the direction of the raw
difference with none of the statistical filters (bootstrap range, false-discovery control, minimum
effect, re-test against weaknesses). If the filtered findings hold up more often than these raw
differences, the filters are doing their job.
"""

import random
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Game, Player
from .insights import MIN_GAMES, MIN_MOVES, SEED, _compare, active_dimensions, analyze_moves, load_move_rows

MIN_TEST_MOVES = 30


@dataclass
class ValidatedFinding:
    key: str
    label: str
    kind: str  # strength | weakness (as found on the older games)
    train_diff: float
    test_diff: float | None
    test_moves: int
    test_ci95: tuple[float, float] | None
    holds_up: bool | None  # None: too few moves in the newer games to tell


def validate(session: Session, player: Player, train_fraction: float = 0.8) -> dict:
    games = list(
        session.execute(
            select(Game.id, Game.played_at).where(Game.player_id == player.id, Game.has_evals.is_(True)).order_by(Game.played_at)
        )
    )
    if len(games) < 50:
        return {
            "status": "insufficient",
            "message": f"Needs at least 50 analyzed games to hold some back; this player has {len(games)}.",
            "train_games": 0,
            "test_games": 0,
            "findings": [],
            "held_up": 0,
            "checked": 0,
        }
    cut = int(len(games) * train_fraction)
    train_ids = {g.id for g in games[:cut]}
    test_ids = {g.id for g in games[cut:]}

    found, _, _ = analyze_moves(session, player.id, train_ids)
    test_rows = load_move_rows(session, player.id, test_ids)
    rng = random.Random(SEED + 11)
    out: list[ValidatedFinding] = []
    for g in found:
        if g.kind not in ("strength", "weakness"):
            continue
        t = _compare(test_rows, g.dimension, g.value, active_dimensions()[g.dimension][g.value], set(), rng)
        moves = t.moves if t else 0
        holds = None
        if t and moves >= MIN_TEST_MOVES:
            holds = (t.diff > 0) == (g.diff > 0)
        out.append(
            ValidatedFinding(
                key=f"{g.dimension}:{g.value}",
                label=g.label,
                kind=g.kind,
                train_diff=g.diff,
                test_diff=t.diff if t else None,
                test_moves=moves,
                test_ci95=t.ci95 if t else None,
                holds_up=holds,
            )
        )
    # Baseline: every group with enough moves in the older games, direction of the raw difference.
    naive_checked = naive_held = 0
    for g in found:
        if g.diff is None or g.games < MIN_GAMES or g.moves < MIN_MOVES or abs(g.diff) < 1e-9:
            continue
        t = _compare(test_rows, g.dimension, g.value, active_dimensions()[g.dimension][g.value], set(), rng)
        if t and t.moves >= MIN_TEST_MOVES and t.diff is not None:
            naive_checked += 1
            naive_held += (t.diff > 0) == (g.diff > 0)
    checked = [f for f in out if f.holds_up is not None]
    held = sum(f.holds_up for f in checked)
    first, last = games[0].played_at, games[-1].played_at
    split_date = games[cut].played_at
    return {
        "status": "ok" if checked else "no_findings",
        "message": (
            f"Findings were computed from {cut} games ({first.date()} to {games[cut - 1].played_at.date()}) and re-checked on "
            f"the {len(test_ids)} newer games (from {split_date.date()} to {last.date()}), which the analysis never saw."
        ),
        "train_games": cut,
        "test_games": len(test_ids),
        "findings": [f.__dict__ for f in out],
        "held_up": held,
        "checked": len(checked),
        "baseline": {"checked": naive_checked, "held_up": naive_held, "chance_pct": 50},
    }
