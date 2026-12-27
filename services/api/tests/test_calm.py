"""Background work steps aside for a game, and still gets done."""

import threading
import time

import pytest

from app.services import calm


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(calm, "_last", float("-inf"))
    monkeypatch.setattr(calm, "QUIET_S", 0.2)


def took(work) -> float:
    start = time.monotonic()
    work()
    return time.monotonic() - start


def test_only_background_threads_step_aside():
    with calm.playing():
        assert took(calm.pause) < 0.05  # the answer someone is waiting for


def test_a_job_waits_for_the_move_and_the_moment_after_it():
    waited = []

    def job():
        with calm.background():
            waited.append(took(calm.pause))

    with calm.playing():
        t = threading.Thread(target=job)
        t.start()
        time.sleep(0.3)
        assert not waited
    t.join(5)
    assert 0.4 < waited[0] < 2


def test_patience_runs_out(monkeypatch):
    monkeypatch.setattr(calm, "PATIENCE_S", 0.3)
    monkeypatch.setattr(calm, "QUIET_S", 60)
    with calm.playing():
        pass
    with calm.background():
        assert took(calm.pause) >= 0.25
        assert took(lambda: [calm.pause() for _ in range(50)]) < 0.2  # someone is still playing, but nobody waits for a move


def test_past_twin_does_not_wait_for_training(monkeypatch):
    from app.services import spar, twin

    class Rows:
        def all(self):
            return []

    class Session:
        def execute(self, _):
            return Rows()

    class P:
        id = -1

    monkeypatch.setattr(spar, "fit_games", lambda *a: "made")
    out = []
    with twin._train_lock:  # as during a training
        t = threading.Thread(target=lambda: out.append(spar.past(Session(), P())), daemon=True)
        t.start()
        t.join(5)
    spar._history.clear()
    assert out == ["made"]


def test_a_sync_without_new_games_does_not_train_again(session, session_factory, loaded, monkeypatch):
    from datetime import timedelta

    from sqlalchemy import func, select

    from app.models import Game, TwinModel
    from app.services import importer, twin

    asked = []
    monkeypatch.setattr(twin, "policy_available", lambda: True)
    monkeypatch.setattr(twin, "enqueue", asked.append)
    sync = lambda: importer.run_import(session_factory, loaded.handle, fetch=lambda *a, **k: [], queue_twin=True)  # noqa: E731
    sync()
    assert asked == [loaded.id]  # no twin yet
    newest = session.scalar(select(func.max(Game.played_at)).where(Game.player_id == loaded.id))
    row = TwinModel(player_id=loaded.id, trained_at=newest + timedelta(hours=1), base_model=twin.base_name(), games=1, positions=1, rating=1500, weights=b"", metrics={})
    session.add(row)
    session.commit()
    sync()
    assert asked == [loaded.id]
    row.trained_at = newest - timedelta(days=1)  # the training after the last games never finished
    session.commit()
    sync()
    assert asked == [loaded.id] * 2
