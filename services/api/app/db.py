from collections.abc import Iterator

from fastapi import HTTPException, Request
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


def normalize_url(url: str) -> str:
    """Hosts hand out postgres:// or postgresql:// URLs; SQLAlchemy needs the psycopg 3 driver named."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def make_engine(url: str):
    url = normalize_url(url)
    is_sqlite = url.startswith("sqlite")
    engine = create_engine(
        url,
        connect_args={"check_same_thread": False} if is_sqlite else {},
        pool_pre_ping=not is_sqlite,
    )
    if is_sqlite:

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()

    return engine


engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


API_DIR = __import__("pathlib").Path(__file__).resolve().parent.parent


class OutdatedDatabase(RuntimeError):
    pass


def run_migrations(url: str | None = None) -> None:
    """Bring the database schema up to date (Alembic). Called on API startup.

    A database created before migrations existed (by create_all) is adopted if its schema is
    current; otherwise we stop with a clear message instead of guessing.
    """
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect

    url = url or settings.database_url
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_DIR / "migrations"))
    cfg.attributes["url"] = url
    cfg.attributes["configure_logger"] = False

    eng = make_engine(url)
    try:
        insp = inspect(eng)
        tables = set(insp.get_table_names())
        if "players" in tables and "alembic_version" not in tables:
            cols = {c["name"] for c in insp.get_columns("moves")} if "moves" in tables else set()
            pcols = {c["name"] for c in insp.get_columns("players")}
            if "game_traits" in tables:
                command.stamp(cfg, "head")  # created by create_all at the latest schema: adopt it
            elif "twin_games" in tables:
                command.stamp(cfg, "c4d8e1f7a205")
            elif "conversations" in tables:
                command.stamp(cfg, "b7e4d2a9c610")
            elif "twin_models" in tables:
                command.stamp(cfg, "a3c1f0b2d9e4")
            elif "drill_attempts" in tables:
                command.stamp(cfg, "7d5029a256bf")
            elif "best_uci" in cols:
                command.stamp(cfg, "d895d93b8be4")
            elif "position_cluster" in cols:
                command.stamp(cfg, "c88a03194f08")
            elif "expected_mistake" in cols and "analysis_status" in pcols:
                command.stamp(cfg, "89696d7e0bee")  # identical to the baseline: adopt, then upgrade
            else:
                raise OutdatedDatabase(
                    f"The database at {url} was created by an older version of the app. "
                    "Delete it (e.g. services/api/chessapp.db) and re-import your games."
                )
    finally:
        eng.dispose()
    command.upgrade(cfg, "head")


INTERRUPTED = "Interrupted by a server restart. Please start it again."


def mark_interrupted_jobs(bind=None) -> int:
    """Imports and analyses run inside the server process, so none can still be running when it starts.

    Without this a job cut off by a restart would say "running" forever, and an analysis could never be
    started again. Only for a server that runs as a single process.
    """
    from sqlalchemy import update

    from .models import Player, TwinGame

    n = 0
    with (bind or engine).begin() as conn:
        for status, error in ((Player.import_status, Player.import_error), (Player.analysis_status, Player.analysis_error)):
            n += conn.execute(update(Player).where(status == "running").values({status: "error", error: INTERRUPTED})).rowcount
        n += conn.execute(
            update(TwinGame)
            .where(TwinGame.analysis_status == "running")
            .values(analysis_status="error", analysis_error=INTERRUPTED)
        ).rowcount
    return n


def init_db(bind=None) -> None:
    from . import models  # noqa: F401  (registers tables)

    Base.metadata.create_all(bind=bind or engine)


def session_for(user_id: int | None):
    """A session factory whose lookups only see this account's players (see importer.find_player)."""
    return lambda: SessionLocal(info={"user_id": user_id})


def request_user_id(request: Request) -> int | None:
    """Who is asking. With accounts on, nobody gets a database session without being signed in."""
    user_id = request.scope.get("user_id")
    if settings.accounts and user_id is None:
        raise HTTPException(401, "Please sign in.")
    return user_id


def get_session(request: Request) -> Iterator[Session]:
    session = session_for(request_user_id(request))()
    try:
        yield session
    finally:
        session.close()


def get_open_session() -> Iterator[Session]:
    """For signing in and up, before there is a user. Never use it to look up players."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
