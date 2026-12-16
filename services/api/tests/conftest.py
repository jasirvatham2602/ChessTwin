import json
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.config import Settings, settings

# Use the built-in defaults, whatever is in .env or the shell: tests must never spend a real OpenAI key,
# load the real models or touch the real database. This has to run before app.db creates its engine.
for _name, _field in Settings.model_fields.items():
    setattr(settings, _name, _field.get_default(call_default_factory=True))
settings.twin_engine_check = False  # real Stockfish would make every twin test slow; tests/test_twin.py turns it on
settings.tablebase_url = ""  # no test asks the internet
settings.auto_analyze_games = 0  # a Stockfish on the developer's machine would start working after every import
settings.database_url = f"sqlite:///{Path(tempfile.mkdtemp()) / 'unused.db'}"

from app import db as db_module
from app.db import get_session, init_db, make_engine
from app.main import app
from app.services.importer import get_or_create_player, import_games

FIXTURE = Path(__file__).parent / "fixtures" / "testplayer.ndjson"


def load_fixture() -> list[dict]:
    return [json.loads(line) for line in FIXTURE.read_text().splitlines() if line.strip()]


@pytest.fixture()
def session_factory(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    init_db(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture()
def session(session_factory):
    s = session_factory()
    yield s
    s.close()


@pytest.fixture()
def loaded(session):
    """A database with the fixture games imported for 'testplayer'."""
    player = get_or_create_player(session, "TestPlayer")
    import_games(session, player, load_fixture())
    return player


@pytest.fixture()
def client(session_factory, loaded, monkeypatch):
    def _get_session():
        s = session_factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_session] = _get_session
    monkeypatch.setattr(db_module, "run_migrations", lambda *a, **k: None)
    monkeypatch.setattr(db_module, "mark_interrupted_jobs", lambda *a, **k: 0)  # would use the real engine
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _no_bundled_policy(monkeypatch):
    """Tests opt in to the Chess twin's network explicitly (see test_twin.with_policy)."""
    monkeypatch.setattr(settings, "policy_path", "")


@pytest.fixture(autouse=True)
def _no_background_work(monkeypatch):
    """Starting the app in a test must not look for new games or pick up old work."""
    from types import SimpleNamespace

    from app import main

    monkeypatch.setattr(main, "jobs", SimpleNamespace(interrupted=lambda: [], resume=lambda todo: None))
    monkeypatch.setattr(settings, "watch_interval_s", 0)
