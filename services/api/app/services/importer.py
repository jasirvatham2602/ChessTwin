"""Import job: fetch games, process them and store them in batches, updating progress as it goes."""

import logging
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Game, Player, TwinModel
from . import chesscom, lichess
from .handles import parse_handle
from .insights import rebuild_insights
from .processing import SkipGame, process_lichess_game

log = logging.getLogger(__name__)
BATCH = 50
MAX_PLIES = 600  # longer games are not real ones


FETCHERS = {"lichess": lichess.iter_user_games, "chesscom": chesscom.iter_user_games}


def find_player(session: Session, handle: str) -> Player | None:
    """Every lookup of a player by name goes through here, so one account can never reach another's data."""
    platform, name = parse_handle(handle)
    return session.scalar(
        select(Player).where(Player.user_id == session.info.get("user_id"), Player.platform == platform, Player.username == name.lower())
    )  # == None becomes IS NULL: without accounts, players have no owner


def get_or_create_player(session: Session, handle: str) -> Player:
    platform, name = parse_handle(handle)
    player = find_player(session, handle)
    if player is None:
        player = Player(user_id=session.info.get("user_id"), platform=platform, username=name.lower(), display_name=name)
        session.add(player)
        session.commit()
    return player


def import_games(
    session: Session,
    player: Player,
    games: Iterable[dict[str, Any]],
) -> tuple[int, int]:
    """Store games for `player`. Returns (stored, skipped). Re-importing a game is a no-op."""
    existing = set(session.scalars(select(Game.source_id).where(Game.player_id == player.id)))
    stored = skipped = 0
    newest_ms = player.latest_game_ms or 0
    pending = 0
    # An account's storage is limited; a server without accounts is its owner's own business.
    room = None
    if player.user_id is not None:
        owned = session.scalar(select(func.count(Game.id)).join(Player).where(Player.user_id == player.user_id))
        room = min(settings.max_games_per_player - len(existing), settings.max_games_per_user - owned)
    for raw in games:
        if room is not None and stored >= room:
            break
        newest_ms = max(newest_ms, raw.get("endTime") or raw.get("createdAt") or 0)
        if raw.get("id") in existing or len((raw.get("moves") or "").split()) > MAX_PLIES:
            skipped += 1
            continue
        try:
            pg = process_lichess_game(raw, player.username, settings.opening_exit_ply)
        except SkipGame as exc:
            log.debug("skip %s: %s", raw.get("id"), exc)
            skipped += 1
            continue
        pg.game.player_id = player.id
        pg.game.moves = pg.moves
        session.add(pg.game)
        existing.add(pg.game.source_id)
        stored += 1
        pending += 1
        if pending >= BATCH:
            player.import_done += pending
            player.import_skipped = skipped
            session.commit()
            pending = 0
    player.import_done += pending
    player.import_skipped = skipped
    player.latest_game_ms = newest_ms or None
    session.commit()
    return stored, skipped


def choose_speeds(player: Player, speeds: list[str]) -> None:
    """Remember which speeds to import. If a new one is added, the next sync looks through older games again."""
    had, now = set(player.speeds or []), set(speeds)
    if had and not (now and now <= had):
        player.latest_game_ms = None
    player.speeds = sorted(now) or None


def run_import(
    session_factory: Callable[[], Session],
    username: str,
    max_games: int | None = None,
    perf_types: list[str] | None = None,
    fetch: Callable[..., Iterable[dict[str, Any]]] | None = None,
    queue_twin: bool = False,
    older: bool = False,
) -> None:
    """Background job entry point. Incremental: only games newer than the last import are fetched."""
    session = session_factory()
    player_id = None
    try:
        player = get_or_create_player(session, username)
        player_id = player.id
        player.import_status = "running"
        player.import_error = None
        player.import_done = 0
        player.import_skipped = 0
        session.commit()
        fetch = fetch or FETCHERS[player.platform]
        games = fetch(
            player.username,
            max_games=max_games or settings.default_max_games,
            since_ms=None if older else player.latest_game_ms,
            perf_types=perf_types,
        )
        before = player.latest_game_ms
        stored, _ = import_games(session, player, games)
        if older and perf_types:  # only some speeds were fetched, so newer games at the others may still be missing
            player.latest_game_ms = before
        rebuild_insights(session, player)
        player.import_status = "done"
        player.last_synced_at = datetime.now(UTC).replace(tzinfo=None)
        session.commit()
        if not queue_twin:
            _refresh_twin(session, player)
        elif _twin_possible():
            from . import twin

            if stored or _twin_behind(session, player):  # opening the app syncs: with nothing new, there is nothing to learn
                twin.enqueue(player.id)
        _analyze_new(session_factory, session, player)
    except Exception as exc:  # report any failure on the player row for the app to show
        session.rollback()
        log.exception("import failed for %s", username)
        player = session.get(Player, player_id, populate_existing=True) if player_id else None
        if player is not None:  # it may have been deleted meanwhile: don't bring it back
            player.import_status = "error"
            player.import_error = str(exc)[:500]
            session.commit()
    finally:
        session.close()


def _analyze_new(session_factory, session: Session, player: Player) -> None:
    """Most findings and all drills need engine analysis, so don't leave it to a button people may not notice."""
    from . import engine

    if settings.accounts or settings.auto_analyze_games <= 0 or player.analysis_status == "running":
        return
    try:
        engine.engine_command()
    except engine.EngineUnavailable:
        return
    handle = player.handle
    session.commit()
    engine.run_analysis(session_factory, handle, settings.auto_analyze_games)  # reports its own failures


def _twin_possible() -> bool:
    from . import twin

    return twin.policy_available()


def _twin_behind(session: Session, player: Player) -> bool:
    """No twin yet, one from another base network, or one that missed games (the server restarted during its training)."""
    from . import twin

    row = session.scalar(select(TwinModel).where(TwinModel.player_id == player.id))
    if row is None or row.base_model != twin.base_name():
        return True
    newest = session.scalar(select(func.max(Game.played_at)).where(Game.player_id == player.id))
    return newest is not None and newest > row.trained_at


def _refresh_twin(session: Session, player: Player) -> None:
    """Keep the player's Chess twin up to date with their games (when the base network is installed)."""
    from . import twin

    if not twin.policy_available():
        return
    try:
        twin.train(session, player)
    except ValueError:  # not enough moves yet
        twin._status[player.id] = {"state": "idle"}
    except Exception:  # the import itself succeeded: never fail it because of the twin
        log.exception("twin refresh failed for %s", player.handle)
        twin._status[player.id] = {"state": "idle"}


run_lichess_import = run_import  # backwards-compatible name


def import_pgn_text(session: Session, handle: str, text: str) -> tuple[Player, int, int]:
    """Import games from pasted/uploaded PGN for the player named in `handle`."""
    from .handles import make_handle
    from .pgn_convert import iter_pgn, pgn_to_raw

    platform, name = parse_handle(handle)
    player = get_or_create_player(session, make_handle("pgn", name) if platform == "lichess" else handle)
    raws = (pgn_to_raw(g) for g in iter_pgn(text))
    stored, skipped = import_games(session, player, raws)
    rebuild_insights(session, player)
    player.import_status = "done"
    player.last_synced_at = datetime.now(UTC).replace(tzinfo=None)
    session.commit()
    return player, stored, skipped
