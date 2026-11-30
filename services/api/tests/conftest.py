import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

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
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _no_bundled_policy(monkeypatch):
    """Tests opt in to the Chess twin's network explicitly (see test_twin.with_policy)."""
    from app.config import settings

    monkeypatch.setattr(settings, "policy_path", "")
