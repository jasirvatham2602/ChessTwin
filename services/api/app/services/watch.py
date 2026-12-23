"""Looks for finished games of players who turned debriefs on, analyzes them and announces the debrief.

Chess.com and Lichess only publish a game once it is over, so nothing here can run during a game. One thread, one player
at a time; each look is the same small request a manual sync makes.
"""

import logging
import subprocess
import sys
import threading
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Game, Player
from . import alerts, debrief, engine, reports
from .importer import FETCHERS, import_games
from .study import _now

log = logging.getLogger(__name__)

MAX_NEW = 20
_stop = threading.Event()
_thread: threading.Thread | None = None


def available() -> bool:
    if settings.watch_interval_s <= 0 or settings.offline_imports:
        return False
    try:
        engine.engine_command()
    except engine.EngineUnavailable:
        return False
    return True


def desktop() -> bool:
    if settings.desktop_notify is not None:
        return settings.desktop_notify and sys.platform == "darwin"
    return sys.platform == "darwin" and not settings.accounts


def notify(title: str, text: str) -> None:
    """A macOS notification. The words are passed as arguments, never as part of the script."""
    script = "on run argv\ndisplay notification (item 2 of argv) with title \"ChessTwin\" subtitle (item 1 of argv)\nend run"
    try:
        subprocess.run(["osascript", "-e", script, title, text], timeout=10, check=False, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        log.warning("could not show a notification", exc_info=True)


def look(session_factory, session: Session, player: Player, fetch=None) -> list:
    """Import and analyze games finished since the last look. Returns their debriefs, newest first."""
    if "running" in (player.import_status, player.analysis_status):
        return []
    before = player.latest_game_ms
    since = before or int((time.time() - 86_400) * 1000)
    games = list((fetch or FETCHERS[player.platform])(player.username, max_games=MAX_NEW, since_ms=since, perf_types=player.speeds or None))
    if not games:
        return []
    known = set(session.scalars(select(Game.id).where(Game.player_id == player.id)))
    import_games(session, player, games)
    if before is None:  # the history hasn't been fetched yet: leave that to the next sync
        player.latest_game_ms = None
    player.last_synced_at = _now()
    session.commit()
    fresh = [g for g in session.scalars(select(Game.id).where(Game.player_id == player.id)) if g not in known]
    if not fresh:
        return []
    engine.run_analysis(session_factory, player.handle, len(fresh))
    session.expire_all()
    return [d for d in debrief.ensure(session, player, limit=max(len(fresh), 1)) if d.game_id in set(fresh) and not d.seen]


def announce(rows: list) -> None:
    if rows and desktop():
        more = f" (+{len(rows) - 1} more)" if len(rows) > 1 else ""
        notify(rows[0].data["title"] + more, rows[0].data["text"])


def tick(session_factory_for) -> None:
    """One look at every watched player."""
    with session_factory_for(None)() as s:
        watched = s.execute(select(Player.id, Player.user_id).where(Player.watch.is_(True), Player.platform != "pgn")).all()
    for player_id, user_id in watched:
        factory = session_factory_for(user_id)
        with factory() as s:
            player = s.get(Player, player_id)
            if player is None:
                continue
            try:
                announce(look(factory, s, player))
                alerts.tell(s, player)
                alerts.digest(s, player)
                if (month := reports.due(s, player)) and alerts.devices(s, player.id):
                    reports.build(s, player, month)
                    alerts.say(s, player.id, "Your Twin Report is ready", "Your month in about 45 seconds.", f"/report?month={month}")
            except Exception:  # a site that is down, or a game that doesn't parse, must not end the watch
                s.rollback()
                log.warning("could not look for new games of %s", player_id, exc_info=True)


def start(session_factory_for) -> None:
    global _thread
    if not available() or (_thread is not None and _thread.is_alive()):
        return
    _stop.clear()

    def run() -> None:
        while not _stop.wait(settings.watch_interval_s):
            try:
                tick(session_factory_for)
            except Exception:
                log.exception("the game watcher failed; trying again at the next look")

    _thread = threading.Thread(target=run, name="game-watch", daemon=True)
    _thread.start()


def stop() -> None:
    _stop.set()
