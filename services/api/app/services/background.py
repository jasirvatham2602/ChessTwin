"""Slow work started from a page (building a Guess the human set, a monthly report): one at a time, in the order asked,
so a small server stays usable. The page asks for the state until it is done."""

import logging
import queue
import threading
from collections.abc import Callable

from .. import db
from . import calm

log = logging.getLogger(__name__)

_state: dict[str, dict] = {}
_todo: "queue.Queue[tuple[str, Callable]]" = queue.Queue()
_lock = threading.Lock()
_worker: threading.Thread | None = None


class CannotDo(ValueError):
    """Something the person should read, unlike a crash."""


def state(key: str) -> dict | None:
    return _state.get(key)


def forget(key: str) -> None:
    if (_state.get(key) or {}).get("state") != "running":
        _state.pop(key, None)


def start(key: str, work: Callable) -> dict:
    """`work(session)` runs in the background. Asking again while it runs changes nothing."""
    global _worker
    with _lock:
        if (_state.get(key) or {}).get("state") == "running":
            return _state[key]
        _state[key] = {"state": "running"}
        _todo.put((key, work))
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_run, name="page-work", daemon=True)
            _worker.start()
    return _state[key]


def _run() -> None:
    while True:
        try:
            key, work = _todo.get(timeout=30)
        except queue.Empty:
            with _lock:
                if _todo.empty():
                    globals()["_worker"] = None
                    return
            continue
        _state[key] = do(work)


def do(work: Callable) -> dict:
    try:
        with db.SessionLocal() as s, calm.background():
            work(s)
        return {"state": "done"}
    except CannotDo as exc:
        return {"state": "error", "error": str(exc)}
    except Exception:
        log.exception("background work failed")
        return {"state": "error", "error": "That didn’t work. Try again in a moment."}
