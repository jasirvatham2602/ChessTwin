"""Alembic environment: uses the app's DATABASE_URL and models, works for SQLite and Postgres."""

from logging.config import fileConfig

from alembic import context

from app import models  # noqa: F401  (registers tables on Base.metadata)
from app.config import settings
from app.db import Base, make_engine, normalize_url

config = context.config
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _url() -> str:
    return normalize_url(config.attributes.get("url") or settings.database_url)


def run_migrations_offline() -> None:
    context.configure(
        url=_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=_url().startswith("sqlite"),
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is None:
        engine = make_engine(_url())
        try:
            with engine.connect() as conn:
                _run(conn)
        finally:
            engine.dispose()
    else:
        _run(connection)


def _run(connection) -> None:
    if connection.dialect.name == "sqlite":
        # Rebuilding a table drops the old copy, which would cascade to every row that refers to it. Must be set
        # outside a transaction; the connection is thrown away afterwards (make_engine turns them on for others).
        connection.commit()
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.commit()
        # Everything or nothing: Python's driver would otherwise start a transaction too late and leave a failed
        # migration half done, which could never be run again.
        connection.exec_driver_sql("BEGIN IMMEDIATE")
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        transactional_ddl=True,
        # SQLite can't ALTER most things in place; batch mode rebuilds tables instead.
        render_as_batch=connection.dialect.name == "sqlite",
    )
    try:
        with context.begin_transaction():
            context.run_migrations()
        connection.commit()
    except BaseException:
        connection.rollback()
        raise


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
