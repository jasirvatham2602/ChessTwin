"""How long the twin thinks: learned from how the player really spends their clock.

Every move of the player's timed games tells which share of the remaining time it took. Those shares are
grouped by speed, by how much of the clock was left and by how far into the game it was; the twin draws one
from the group that fits. Players with too few timed games get a typical pattern instead. Short clocks are
always spent in small steps, so the twin doesn't lose on time by thinking.
"""

from __future__ import annotations

import bisect
import threading
from collections import OrderedDict, defaultdict

import chess
import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Game, Move, Player
from .pgn_convert import speed_from_time_control

NO_CLOCK = (500, 701)
MIN_MS = 250
MIN_SAMPLES = 25
MAX_GAMES = 400  # the newest ones
FRAC_EDGES = [0.05, 0.1, 0.2, 0.4, 0.6, 0.8]
PLY_EDGES = [9, 17, 25, 41, 61]

Habits = dict[tuple, np.ndarray]  # (speed, share of clock left, stage), with None = any
_cache: OrderedDict[int, tuple[tuple, Habits]] = OrderedDict()
_lock = threading.Lock()
KEEP = 32


def habits(session: Session, player: Player) -> Habits:
    stamp = tuple(session.execute(select(func.count(Game.id), func.max(Game.id)).where(Game.player_id == player.id)).one())
    with _lock:
        hit = _cache.get(player.id)
        if hit and hit[0] == stamp:
            _cache.move_to_end(player.id)
            return hit[1]
    learned = learn(session, player)
    with _lock:
        _cache[player.id] = (stamp, learned)
        _cache.move_to_end(player.id)
        while len(_cache) > KEEP:
            _cache.popitem(last=False)
    return learned


def learn(session: Session, player: Player) -> Habits:
    newest = (
        select(Game.id)
        .where(Game.player_id == player.id, Game.clock_initial_s > 0, Game.speed != "correspondence")
        .order_by(Game.played_at.desc(), Game.id.desc())
        .limit(MAX_GAMES)
    )
    rows = session.execute(
        select(Move.game_id, Move.ply, Move.clock_cs, Game.clock_initial_s, Game.clock_increment_s)
        .join(Game, Move.game_id == Game.id)
        .where(Move.game_id.in_(newest), Move.by_player.is_(True))
        .order_by(Move.game_id, Move.ply)
    )
    cells: dict[tuple, list[float]] = defaultdict(list)
    game, before = None, None
    for gid, ply, clock_cs, initial, inc in rows:
        if gid != game:
            game, before = gid, float(initial)
            speed = speed_from_time_control(f"{initial}+{inc or 0}")
        now = clock_cs / 100 if clock_cs is not None else None
        if before and now is not None:
            share = max(0.0, (before + (inc or 0) - now) / before)
            # A first move that "took" a third of the clock is a clock set differently (berserk, odds), not a think.
            if share < 1 and not (ply <= 2 and share > 0.3):
                f, p = bisect.bisect_right(FRAC_EDGES, before / initial), bisect.bisect_right(PLY_EDGES, ply)
                for key in ((speed, f, p), (None, f, p), (speed, None, p), (None, None, p), (speed, f, None), (None, f, None)):
                    cells[key].append(share)
        before = now
    return {k: np.array(v, dtype=np.float32) for k, v in cells.items() if len(v) >= MIN_SAMPLES}


def _typical_share(ply: int, rng: np.random.Generator) -> float:
    median = 0.007 if ply <= 12 else 0.018 if ply <= 20 else 0.026
    return float(median * np.exp(0.8 * rng.standard_normal()))


def think_ms(
    learned: Habits | None,
    fen: str,
    clock_ms: int | None,
    initial_s: float | None = None,
    increment_s: float | None = None,
    ply: int | None = None,
    rng: np.random.Generator | None = None,
) -> int:
    rng = rng or np.random.default_rng()
    if clock_ms is None:
        return int(rng.integers(*NO_CLOCK))
    board = chess.Board(fen)
    # A game that starts from a later position is already past the opening, whatever its own move count says.
    ply = max(ply or 1, board.ply() + 1)
    inc = increment_s or 0.0
    initial = max(initial_s or 0.0, 1.0) if initial_s else max(clock_ms / 1000, 1.0)
    frac = clock_ms / 1000 / initial
    speed = speed_from_time_control(f"{initial}+{inc}")
    f, p = bisect.bisect_right(FRAC_EDGES, frac), bisect.bisect_right(PLY_EDGES, ply)
    tiers: list[tuple] = [(speed, f, p), (None, f, p)]
    if frac >= 0.2:  # with time left, the stage of the game matters most; in a scramble, the clock does
        tiers += [(speed, None, p), (None, None, p)]
    else:
        tiers += [(speed, f, None), (None, f, None)]
    pool = next((learned[k] for k in tiers if k in learned), None) if learned else None
    share = float(rng.choice(pool)) * float(rng.uniform(0.85, 1.15)) if pool is not None else _typical_share(ply, rng)
    ms = share * clock_ms
    if board.legal_moves.count() <= 1:
        ms = min(ms, 1200)
    return _capped(ms, clock_ms, inc)


def _capped(ms: float, clock_ms: int, inc: float) -> int:
    """Never a big bite out of the clock, and small ones when it is short (an increment gives some of it back)."""
    part = 0.2 if clock_ms >= 30_000 else 0.12 if clock_ms >= 10_000 else 0.08
    cap = max(part * clock_ms, min(800 * inc, 0.3 * clock_ms))
    out = max(MIN_MS, min(ms, cap))
    return int(min(out, clock_ms / 2))
