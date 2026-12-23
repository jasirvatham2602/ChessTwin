"""Stockfish worker: evaluate games that arrived without engine analysis.

Chess.com games and Lichess games nobody requested analysis for have no evals, so they count for
results but not for move quality. This worker runs a local UCI engine (Stockfish) over them, fills
in the same per-move fields Lichess's analysis would, and rebuilds the player's insights.

Install Stockfish (macOS: `brew install stockfish`) or set CHESSAPP_STOCKFISH_PATH.
"""

import logging
import shutil
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import chess
import chess.engine
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Game, Move, Player
from . import calm
from .insights import rebuild_insights
from .processing import apply_evals

log = logging.getLogger(__name__)


ENGINE_LOCK = threading.Lock()  # one game at a time, whoever asked: small servers have one core


class EngineUnavailable(RuntimeError):
    pass


def engine_command() -> list[str]:
    path = settings.stockfish_path or shutil.which("stockfish")
    if not path:
        raise EngineUnavailable(
            "Stockfish isn't installed. Install it (macOS: brew install stockfish) or set CHESSAPP_STOCKFISH_PATH."
        )
    return [path] if isinstance(path, str) else list(path)


@contextmanager
def open_engine(command: list[str] | None = None):
    engine = chess.engine.SimpleEngine.popen_uci(command or engine_command())
    try:
        if settings.engine_threads > 1:
            engine.configure({"Threads": settings.engine_threads})
        yield engine
    finally:
        engine.quit()


def evaluate_line(engine: chess.engine.SimpleEngine, sans: list[str], limit: chess.engine.Limit, start_fen: str | None = None) -> Iterator[dict]:
    """White-POV evals of the start position and then after every move, one at a time, in Lichess's analysis
    format, plus "best": the engine's preferred move in the position before each move."""
    board = chess.Board(start_fen) if start_fen else chess.Board()
    info = engine.analyse(board, limit)
    best_next = _best(info)
    yield _score(info)
    for san in sans:
        board.push_san(san)
        entry: dict = {}
        if best_next:
            entry["best"] = best_next
        if board.is_checkmate():
            entry["mate"] = 1 if board.turn == chess.BLACK else -1  # the side that just moved mated
            best_next = None
        elif board.is_game_over():
            entry["eval"] = 0
            best_next = None
        else:
            calm.wait(3)
            info = engine.analyse(board, limit)
            entry |= _score(info)
            best_next = _best(info)
        yield entry


def evaluate_game(engine: chess.engine.SimpleEngine, sans: list[str], limit: chess.engine.Limit, start_fen: str | None = None) -> list[dict]:
    """White-POV evals after every move, in Lichess's analysis format, plus "best": the engine's
    preferred move in the position before each move (from the previous position's principal variation)."""
    return list(evaluate_line(engine, sans, limit, start_fen))[1:]


def _score(info: dict) -> dict:
    score = info["score"].white()
    return {"mate": score.mate()} if score.is_mate() else {"eval": score.score()}


def _best(info: dict) -> str | None:
    pv = info.get("pv")
    return pv[0].uci() if pv else None


def games_needing_analysis(session: Session, player: Player, max_games: int) -> list[Game]:
    return list(
        session.scalars(
            select(Game)
            .where(Game.player_id == player.id, Game.has_evals.is_(False))
            .order_by(Game.played_at.desc())
            .limit(max_games)
        )
    )


def analyze_player(
    session: Session,
    player: Player,
    max_games: int = 100,
    depth: int | None = None,
    command: list[str] | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> int:
    """Analyze up to `max_games` of the player's unanalyzed games (newest first). Returns how many."""
    games = games_needing_analysis(session, player, max_games)
    if not games:
        return 0
    limit = chess.engine.Limit(depth=depth or settings.engine_depth, time=3.0)  # time: no position can stall the rest
    done = 0
    with open_engine(command) as engine:
        for game in games:
            moves = list(session.scalars(select(Move).where(Move.game_id == game.id).order_by(Move.ply)))
            session.commit()  # nothing open while waiting for the engine
            with ENGINE_LOCK:
                evals = evaluate_game(engine, [m.san for m in moves], limit)
            apply_evals(game, moves, evals, settings.opening_exit_ply)
            done += 1
            if progress:
                progress(done, len(games))
            # After every game: SQLite has one writer, and an open transaction would keep everyone else from
            # saving anything (even signing in) while the engine thinks about the next game.
            session.commit()
    session.commit()
    rebuild_insights(session, player)
    return done


def run_analysis(session_factory, handle: str, max_games: int = 100, command: list[str] | None = None) -> None:
    """Background job: analyze games and report progress on the player row."""
    from .importer import find_player

    session = session_factory()
    try:
        player = find_player(session, handle)
        if player is None:
            return
        player.analysis_status = "running"
        player.analysis_error = None
        player.analysis_done = 0
        player.analysis_total = len(games_needing_analysis(session, player, max_games))
        session.commit()

        def progress(done: int, total: int) -> None:
            player.analysis_done = done

        analyze_player(session, player, max_games, command=command, progress=progress)
        player.analysis_status = "done"
        session.commit()
    except Exception as exc:
        session.rollback()
        log.exception("analysis failed for %s", handle)
        player = find_player(session, handle)
        if player:
            player.analysis_status = "error"
            player.analysis_error = str(exc)[:500]
            session.commit()
    finally:
        session.close()
