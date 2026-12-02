"""Engine check for the twin's moves: keep its mistakes as frequent and as big as the player's own.

The network sees patterns, not tactics, and the capture search in blunder.py only catches pieces left hanging.
Neither sees a queen lost to a fork, a pin or a mating threat, and sampling from the network's long tail of odd
moves adds more of those. Before the twin plays, Stockfish scores its likely candidates in win-chance points and
each candidate is weighted by how often the player makes a move that costs that much:

* ok (under 10 points lost): unchanged;
* mistake (10 to 25 points) and blunder (25 or more): scaled down to the player's own rate;
* unchecked (moves outside the candidates, which the engine never looked at): scaled to how often the player
  really plays such an unlikely move.

The factors are learned per player on their held-out games (calibrate), so a player who blunders more keeps a
twin that blunders more. The same search settings are used for learning and for playing, so the two agree.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Sequence

import chess
import chess.engine
import numpy as np

from .chessmath import win_pct

log = logging.getLogger(__name__)

BANDS = ("ok", "mistake", "blunder", "unchecked")
# For twins trained without the engine check, and for the generic player: the factors fitted on two real players
# (Lichess around 1900, Chess.com around 1700) were mistake 0.36-0.47, blunder 0.17 and unchecked 0.97-1.31.
DEFAULT = {"ok": 1.0, "mistake": 0.4, "blunder": 0.15, "unchecked": 1.0}
PRIOR_WEIGHT = 3.0  # positions' worth of pull toward DEFAULT when a band has few examples
MASS, MAX_CANDIDATES, MIN_CANDIDATES = 0.97, 10, 3
NODES = 30_000  # per search; two searches per move. 30k matched players as well as 100k in tests on real games
LOW_CLOCK_MS, LOW_CLOCK_NODES = 15_000, 8_000  # a twin short of time answers faster (and, like people, checks less)
CALIBRATION_POSITIONS = 300
MATE = 10_000


def band(loss: float) -> str:
    return "ok" if loss < 10 else "mistake" if loss < 25 else "blunder"


def candidates(p: np.ndarray) -> list[int]:
    """The moves worth checking: the most likely ones until they cover MASS of the probability."""
    picked, mass = [], 0.0
    for j in np.argsort(-p):
        if len(picked) >= MAX_CANDIDATES or (mass >= MASS and len(picked) >= MIN_CANDIDATES):
            break
        picked.append(int(j))
        mass += float(p[j])
    return picked


def losses(engine: chess.engine.SimpleEngine, board: chess.Board, moves: Sequence[chess.Move], check: Sequence[int], nodes: int = NODES) -> dict[int, float]:
    """Win-chance points each checked move gives away, against the best move in the position."""
    limit = chess.engine.Limit(nodes=nodes, time=2.0)  # time: a slow server never stalls a game
    best = engine.analyse(board, limit)
    top = best["score"].pov(board.turn).score(mate_score=MATE)
    infos = engine.analyse(board, chess.engine.Limit(nodes=nodes * 2, time=3.0), multipv=len(check), root_moves=[moves[j] for j in check])
    scores: dict[int, int] = {}
    for info in infos:
        if "pv" in info and info["pv"]:
            scores[moves.index(info["pv"][0])] = info["score"].pov(board.turn).score(mate_score=MATE)
    top = max([top, *scores.values()])
    return {j: max(0.0, win_pct(top) - win_pct(s)) for j, s in scores.items()}


def bands_of(n: int, checked: dict[int, float]) -> np.ndarray:
    out = np.array(["unchecked"] * n, dtype=object)
    for j, loss in checked.items():
        out[j] = band(loss)
    return out


def reweight(p: np.ndarray, bands: np.ndarray, factors: dict) -> np.ndarray:
    q = p * np.array([factors.get(b, DEFAULT[b]) for b in bands], dtype=np.float64)
    s = q.sum()
    return q / s if s > 0 else p


Sample = tuple[np.ndarray, np.ndarray, str]  # twin probabilities, band of each legal move, band of the move played


def _fit(samples: list[Sample]) -> dict:
    played = {b: sum(1 for _, _, t in samples if t == b) for b in BANDS}
    f = dict(DEFAULT)
    for _ in range(10):  # each band's factor changes the others' share: a few rounds settle it
        expected = dict.fromkeys(BANDS, 0.0)
        for p, bands, _ in samples:
            q = reweight(p, bands, f)
            for b in BANDS:
                expected[b] += float(q[bands == b].sum())
        for b in BANDS:
            ratio = (played[b] + PRIOR_WEIGHT * DEFAULT[b]) / (expected[b] + PRIOR_WEIGHT * DEFAULT[b])
            f[b] = float(np.clip(f[b] * ratio, 0.005, 2.0))
        f = {b: f[b] / f["ok"] for b in BANDS}
    return f


def _rate(samples: list[Sample], factors: dict | None, which: str) -> float:
    """Percent of moves the twin would play in this band, on average over the positions."""
    total = sum(float((reweight(p, bands, factors) if factors else p)[bands == which].sum()) for p, bands, _ in samples)
    return 100 * total / max(1, len(samples))


def calibrate(samples: list[Sample]) -> dict:
    """Factors that make the twin's moves fall into each band as often as the player's did.

    The "after" rates are cross-fitted (factors learned on one half of the positions, measured on the other), so
    they show how the check does on positions it wasn't tuned on."""
    n = max(1, len(samples))
    played = {b: sum(1 for _, _, t in samples if t == b) for b in BANDS}
    halves = (samples[0::2], samples[1::2])
    fitted = [_fit(h) for h in halves]

    def after(which: str) -> float:
        parts = [(_rate(halves[1 - k], fitted[k], which), len(halves[1 - k])) for k in (0, 1) if halves[1 - k]]
        return round(sum(r * m for r, m in parts) / max(1, sum(m for _, m in parts)), 2)

    return {
        "factors": {b: round(v, 4) for b, v in _fit(samples).items()},
        "positions": len(samples),
        "player_blunder_pct": round(100 * played["blunder"] / n, 2),
        "before_blunder_pct": round(_rate(samples, None, "blunder"), 2),
        "after_blunder_pct": after("blunder"),
        "player_mistake_pct": round(100 * played["mistake"] / n, 2),
        "after_mistake_pct": after("mistake"),
    }


# ------------------------------------------------------------------------------------------ the engine for play
# A fresh Stockfish per move: starting one takes a few milliseconds, and a process kept open between moves would keep
# the server from shutting down cleanly. One search at a time, apart from the game-analysis worker's engine.
_engine_lock = threading.Lock()


def check(board: chess.Board, moves: Sequence[chess.Move], p: np.ndarray, factors: dict | None, nodes: int | None = None) -> tuple[np.ndarray, dict[int, float]] | None:
    """The twin's probabilities after the engine check, and the losses it found; None when there's no engine."""
    from .engine import EngineUnavailable

    from .engine import open_engine

    cands = candidates(p)
    try:
        with _engine_lock, open_engine() as eng:
            eng.configure({"Hash": 16})
            found = losses(eng, board, moves, cands, nodes or NODES)
    except (EngineUnavailable, OSError, chess.engine.EngineError, chess.engine.EngineTerminatedError):
        log.warning("twin engine check skipped", exc_info=True)
        return None
    if not found:
        return None
    return reweight(p, bands_of(len(moves), found), factors or DEFAULT), found
