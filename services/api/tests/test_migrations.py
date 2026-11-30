import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect

from app.db import Base, OutdatedDatabase, init_db, make_engine, run_migrations


def test_migrations_build_the_current_schema(tmp_path):
    url = f"sqlite:///{tmp_path / 'm.db'}"
    run_migrations(url)
    eng = make_engine(url)
    with eng.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == [], f"models and migrations disagree: {diff}. Run: alembic revision --autogenerate"
    assert "alembic_version" in inspect(eng).get_table_names()
    run_migrations(url)  # idempotent


def test_adopts_a_current_database_created_without_migrations(tmp_path):
    url = f"sqlite:///{tmp_path / 'old.db'}"
    init_db(make_engine(url))
    run_migrations(url)
    assert "alembic_version" in inspect(make_engine(url)).get_table_names()


def test_refuses_an_outdated_database(tmp_path):
    url = f"sqlite:///{tmp_path / 'ancient.db'}"
    eng = make_engine(url)
    with eng.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE players (id INTEGER PRIMARY KEY, username TEXT)")
        conn.exec_driver_sql("CREATE TABLE moves (id INTEGER PRIMARY KEY)")
    with pytest.raises(OutdatedDatabase, match="Delete it"):
        run_migrations(url)


def test_host_style_postgres_urls_are_normalized():
    from app.db import normalize_url

    assert normalize_url("postgres://u:p@h:5432/db") == "postgresql+psycopg://u:p@h:5432/db"
    assert normalize_url("postgresql://u@h/db") == "postgresql+psycopg://u@h/db"
    assert normalize_url("postgresql+psycopg://u@h/db") == "postgresql+psycopg://u@h/db"
    assert normalize_url("sqlite:///x.db") == "sqlite:///x.db"
