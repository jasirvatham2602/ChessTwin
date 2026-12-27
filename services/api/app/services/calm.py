"""Keeps a small server quick while someone is playing: slow background work stands still around a twin's move.

Everything shares one processor. Measuring a player's style, training a twin or naming mistakes takes minutes, and a
twin's move in the middle of it took several times as long as it should, while its clock was seen to run.
"""

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

QUIET_S = 6.0  # after a move: the player's own thinking time, so the next answer finds the server free too
PATIENCE_S = 180.0  # how long one job stands still in all. After that it only steps aside while a move is worked out,
# so that a busy evening can't keep a new player's twin from ever being finished.
_lock = threading.Lock()
_active = 0
_last = float("-inf")
_job = threading.local()  # set in threads that do background work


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


@contextmanager
def background() -> Iterator[None]:
    """Around a slow job in a thread of its own. Only there does `pause` do anything."""
    before = getattr(_job, "left", None)
    _job.left = PATIENCE_S
    try:
        yield
    finally:
        _job.left = before


def busy() -> bool:
    return _active > 0 or time.monotonic() - _last < QUIET_S


def wait(limit: float = 15.0) -> None:
    """For background work, between two pieces of it. Never longer than `limit`, so it still gets done during long games."""
    end = time.monotonic() + limit
    while busy() and time.monotonic() < end:
        time.sleep(0.1)


def pause() -> None:
    """Like `wait`, for code that also runs while someone is waiting for its answer: there it returns at once.

    Never call it while holding something a move needs (a lock, an unsaved change): the two would wait for each other."""
    left = getattr(_job, "left", None)
    if left is None or not busy():
        return
    start = time.monotonic()
    if left > 0:
        wait(min(left, 15.0))
        _job.left = left - (time.monotonic() - start)
    else:
        while _active and time.monotonic() - start < 3:
            time.sleep(0.05)
