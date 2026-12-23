"""Work that a restart cut off: imports and analyses that were running when the server stopped start again by themselves.

Both are safe to repeat: games already stored are skipped and analyzed games are left alone, so they carry on where
they stopped. (The arena does the same for its events.) Only for one person's own server: with accounts on, a restart
must not set off everyone's jobs at once.
"""

import logging
import threading

from sqlalchemy import select

from .. import db
from ..models import Player

log = logging.getLogger(__name__)


def interrupted() -> list[tuple[int, str]]:
    """(player id, "import" or "analysis") for everything still marked as running. Call before the marks are cleared."""
    with db.SessionLocal() as s:
        rows = s.execute(select(Player.id, Player.import_status, Player.analysis_status, Player.platform)).all()
    return [(r.id, "import") for r in rows if r.import_status == "running" and r.platform != "pgn"] + [
        (r.id, "analysis") for r in rows if r.analysis_status == "running" and r.import_status != "running"
    ]


def _run(todo: list[tuple[int, str]]) -> None:
    from .engine import run_analysis
    from .importer import run_import

    for player_id, kind in todo:
        with db.SessionLocal() as s:
            p = s.get(Player, player_id)
            if p is None:
                continue
            handle, speeds, left = p.handle, p.speeds, max(1, p.analysis_total - p.analysis_done)
        factory = db.session_for(None)
        log.info("picking up the interrupted %s of %s", kind, handle)
        if kind == "import":
            # Older games may be missing: an import stores the newest first and notes its place only at the end.
            run_import(factory, handle, None, speeds or None, None, True)
        else:
            run_analysis(factory, handle, left)


def resume(todo: list[tuple[int, str]]) -> threading.Thread | None:
    if not todo:
        return None
    t = threading.Thread(target=_run, args=(todo,), name="resume-jobs", daemon=True)
    t.start()
    return t
