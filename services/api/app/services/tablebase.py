"""Exact results for small endings (Syzygy tablebases): won, drawn or lost with best play, not an engine's opinion.

Up to 4 pieces, kings included, comes from the tables in models/syzygy. For 5 to 7 pieces the position alone is sent
to the public Lichess tablebase (the files would take gigabytes). When that doesn't answer, the caller is told
nothing is known and uses the engine instead. A win that the fifty-move rule would turn into a draw counts as a draw.
"""

import logging
import threading
import time
from functools import lru_cache
from pathlib import Path

import chess
import chess.syzygy
import httpx

from ..config import settings

log = logging.getLogger(__name__)
FOLDER = Path(__file__).resolve().parents[2] / "models" / "syzygy"
LOCAL_MEN, ONLINE_MEN = 4, 7
REST_S = 120.0  # after a failed request, how long before asking again
WINS, LOSSES = {"win", "syzygy-win", "maybe-win"}, {"loss", "syzygy-loss", "maybe-loss"}
DRAWS = {"draw", "cursed-win", "blessed-loss"}

_lock = threading.Lock()
_known: dict[str, dict[str, int]] = {}
_quiet_until = 0.0


@lru_cache(maxsize=1)
def _tables() -> chess.syzygy.Tablebase | None:
    return chess.syzygy.open_tablebase(str(FOLDER)) if FOLDER.is_dir() else None


def _ended(board: chess.Board) -> int | None:
    if board.is_checkmate():
        return -1
    return 0 if board.is_stalemate() or board.is_insufficient_material() else None


def local(board: chess.Board) -> int | None:
    """1, 0 or -1 for the side to move, from the tables that come with the app."""
    if (over := _ended(board)) is not None:
        return over
    tables = _tables()
    if tables is None or chess.popcount(board.occupied) > LOCAL_MEN or board.castling_rights:
        return None
    with _lock:
        wdl = tables.get_wdl(board)
    return None if wdl is None else (wdl > 1) - (wdl < -1)


def _ask(fen: str) -> dict:
    r = httpx.get(settings.tablebase_url, params={"fen": fen}, headers={"User-Agent": settings.user_agent}, timeout=3.0)
    r.raise_for_status()
    return r.json()


def moves(board: chess.Board) -> dict[str, int] | None:
    """Every legal move with the result it leads to for the side making it: 1 wins, 0 draws, -1 loses. None if unknown."""
    global _quiet_until
    men = chess.popcount(board.occupied)
    if board.castling_rights or men > ONLINE_MEN or not board.is_valid():
        return None
    out: dict[str, int] = {}
    if men <= LOCAL_MEN:
        for m in board.legal_moves:
            board.push(m)
            v = local(board)
            board.pop()
            if v is None:
                return None
            out[m.uci()] = -v
        return out
    if not settings.tablebase_url or settings.offline_imports:
        return None
    key = board.epd()
    if key in _known:
        return _known[key]
    if time.monotonic() < _quiet_until:
        return None
    try:
        for m in _ask(board.fen())["moves"]:
            c = m["category"]  # for the opponent, who moves next
            if c not in WINS | LOSSES | DRAWS:
                return None
            out[m["uci"]] = 1 if c in LOSSES else -1 if c in WINS else 0
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        log.info("Tablebase not reachable, using the engine: %s", exc)
        _quiet_until = time.monotonic() + REST_S
        return None
    if set(out) != {m.uci() for m in board.legal_moves}:
        return None
    if len(_known) > 5000:
        _known.clear()
    _known[key] = out
    return out


def result(board: chess.Board) -> int | None:
    """1, 0 or -1 for the side to move, or None if unknown."""
    if (v := local(board)) is not None:
        return v
    known = moves(board)
    return max(known.values()) if known else None
