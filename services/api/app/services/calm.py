"""Keeps a small server quick while someone is playing: slow background work stands still around a twin's move.

Everything shares one processor. Measuring a player's style or naming their mistakes takes minutes, and a twin's move in
the middle of it took several times as long as it should, while its clock was seen to run.
"""

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

QUIET_S = 6.0  # after a move: the player's own thinking time, so the next answer finds the server free too
_lock = threading.Lock()
_active = 0
_last = float("-inf")


@contextmanager
def playing() -> Iterator[None]:
    """Around working out a twin's move."""
    global _active, _last
    with _lock:
        _active += 1
    try:
        yield
    finally:
        with _lock:
            _active -= 1
            _last = time.monotonic()


def busy() -> bool:
    return _active > 0 or time.monotonic() - _last < QUIET_S


def wait(limit: float = 15.0) -> None:
    """For background work, between two pieces of it. Never longer than `limit`, so it still gets done during long games."""
    end = time.monotonic() + limit
    while busy() and time.monotonic() < end:
        time.sleep(0.1)
