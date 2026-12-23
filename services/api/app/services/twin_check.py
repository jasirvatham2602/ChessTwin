"""How strong a twin plays: Stockfish prices its candidate moves, and the twin's rating decides how often it picks a bad one.

The network knows which moves look natural, not which ones lose a piece. Before a twin plays, its likely moves and the
engine's best few are scored, and every candidate becomes exp(-cost / patience) times as likely as the network had it.
Patience comes from the rating: a strong twin nearly always turns down an expensive move, a weak one often doesn't.
Style survives, because among moves of about equal value the network's preferences decide.

Two things this replaces, both found in real games (December 2026). Factors tuned to the player's own blunder rate
meant that a twin set 400 points higher still blundered like the player. And cost was counted in win chance alone, so
that in a losing position a twin would drop another piece for "free"; cost now also counts centipawns.

Calibration. Twins at three settings of patience played 24 games each against Stockfish limited to a fixed level
(UCI_Elo): patience 12 performed at about 1055, 6 at 1796 and 3 at 2511, which is a straight line in log(patience).
Those levels are not human ratings. On 500 positions from the rapid games of a player rated about 1950, the player
gave away as much per move as Stockfish limited to about 1600, hence OFFSET. That rests on one player and on how
Stockfish limits itself, so a twin's rating is an estimate: good to a couple of hundred points, not to ten.
"""

from __future__ import annotations

import logging
import math
import threading
from collections.abc import Sequence

import chess
import chess.engine
import numpy as np

from .chessmath import win_pct

log = logging.getLogger(__name__)

MASS, MAX_CANDIDATES, MIN_CANDIDATES = 0.97, 10, 3
BEST = 5  # the engine's own top moves are candidates too, or a strong twin could only choose among natural moves
FLOOR = 0.01  # how likely a move the network never thought of counts as being
NODES = 60_000  # per search, two searches a move
LOW_CLOCK_MS, LOW_CLOCK_NODES = 15_000, 8_000  # a twin short of time answers faster (and, like people, checks less)
MATE = 10_000
OFFSET = 375  # a human rating minus the UCI_Elo that gives away as much per move
PIECE = 0.04  # points of cost per centipawn, so that a piece costs 12 even when the game is already decided


def patience(rating: float) -> float:
    """Points of cost that make a move e times less likely."""
    return float(np.clip(12 * math.exp(-(rating - OFFSET - 1055) / 1050), 1.2, 30))


def cost(best: int, cp: int) -> float:
    """What a move gives away: win-chance points, or material when the game is decided anyway."""
    return max(0.0, win_pct(best) - win_pct(cp), PIECE * min(best - cp, 1000) if cp < 900 else 0.0)


def candidates(p: np.ndarray) -> list[int]:
    """The moves worth checking: the most likely ones until they cover MASS of the probability."""
    picked, mass = [], 0.0
    for j in np.argsort(-p):
        if len(picked) >= MAX_CANDIDATES or (mass >= MASS and len(picked) >= MIN_CANDIDATES):
            break
        picked.append(int(j))
        mass += float(p[j])
    return picked


def costs(engine: chess.engine.SimpleEngine, board: chess.Board, moves: Sequence[chess.Move], check: Sequence[int], nodes: int = NODES) -> dict[int, float]:
    """The cost of every move in `check` and of the engine's best few."""
    scores: dict[int, int] = {}

    def look(count: int, roots: list[chess.Move] | None) -> None:
        # time: a slow server never stalls a game
        for info in engine.analyse(board, chess.engine.Limit(nodes=nodes, time=2.0), multipv=count, root_moves=roots):
            if info.get("pv"):
                scores[moves.index(info["pv"][0])] = info["score"].pov(board.turn).score(mate_score=MATE)

    look(min(BEST, len(moves)), None)
    rest = [j for j in check if j not in scores]
    if rest:
        look(len(rest), [moves[j] for j in rest])
    best = max(scores.values())
    return {j: cost(best, s) for j, s in scores.items()}


def reweight(p: np.ndarray, found: dict[int, float], rating: float) -> np.ndarray:
    """The twin's move probabilities at a strength. Moves nobody looked at are left out."""
    q = np.zeros(len(p))
    soft = patience(rating)
    for j, c in found.items():
        q[j] = (p[j] + FLOOR) * math.exp(-c / soft)
    return q / q.sum()


# A fresh Stockfish per move: starting one takes a few milliseconds, and a process kept open between moves would keep
# the server from shutting down cleanly. One search at a time, apart from the game-analysis worker's engine.
_engine_lock = threading.Lock()


def check(board: chess.Board, moves: Sequence[chess.Move], p: np.ndarray, rating: float, nodes: int | None = None) -> tuple[np.ndarray, dict[int, float]] | None:
    """The twin's probabilities at this strength, and the costs behind them; None when there's no engine."""
    from .engine import EngineUnavailable, open_engine

    try:
        with _engine_lock, open_engine() as eng:
            eng.configure({"Hash": 16})
            found = costs(eng, board, moves, candidates(p), nodes or NODES)
    except (EngineUnavailable, OSError, chess.engine.EngineError, chess.engine.EngineTerminatedError):
        log.warning("twin engine check skipped", exc_info=True)
        return None
    return (reweight(p, found, rating), found) if found else None
