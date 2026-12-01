import gzip
import sqlite3

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db import INTERRUPTED, make_engine, mark_interrupted_jobs, run_migrations
from app.services import backup as backup_svc
from app.services.backup import BackupError, Backups
from app.web import WebApp


@pytest.fixture()
def env(tmp_path):
    """A migrated database kept open in WAL mode, as in the running app, and an attached bucket."""
    bucket = tmp_path / "bucket"
    bucket.mkdir()
    url = f"sqlite:///{tmp_path / 'live' / 'app.db'}"
    (tmp_path / "live").mkdir()
    run_migrations(url)
    b = Backups(url, str(bucket))
    con = make_engine(url).raw_connection()
    yield b, con, bucket, tmp_path
    con.close()


def add(con, name, status="done"):
    con.cursor().execute(
        "INSERT INTO players (platform, username, display_name, import_status, import_done, import_skipped, analysis_status, analysis_done, analysis_total)"
        " VALUES ('lichess', ?, ?, ?, 0, 0, 'idle', 0, 0)",
        (name, name, status),
    )
    con.commit()


def restored(bucket, tmp_path):
    b = Backups(f"sqlite:///{tmp_path / 'fresh' / 'app.db'}", str(bucket))
    assert b.restore()
    con = sqlite3.connect(b.db)
    rows = dict(con.execute("SELECT username, import_status FROM players").fetchall())
    con.close()
    return rows


def test_round_trip_includes_uncheckpointed_writes(env):
    b, con, bucket, tmp = env
    add(con, "ann")
    assert b.backup()
    assert restored(bucket, tmp) == {"ann": "done"}


def test_only_backs_up_changes(env):
    b, con, bucket, _ = env
    add(con, "ann")
    assert b.backup()
    assert b.backup() is None
    add(con, "bob")
    assert b.backup()
    assert len(b.files()) == 2


def test_damaged_newest_falls_back_and_all_damaged_refuses(env):
    b, con, bucket, tmp = env
    add(con, "ann")
    good = b.backup()
    newest = bucket / "chessapp-29990101T000000000000.db.gz"
    newest.write_bytes(good.read_bytes()[:-200])
    (bucket / "chessapp-29990102T000000000000.db.gz").write_bytes(b"")
    (bucket / "chessapp-29990103T000000000000.db.gz").write_bytes(gzip.compress(b"not a database" * 999))
    assert restored(bucket, tmp) == {"ann": "done"}
    good.write_bytes(b"")
    b2 = Backups(f"sqlite:///{tmp / 'x.db'}", str(bucket))
    with pytest.raises(BackupError, match="can be read"):
        b2.restore()
    assert not b2.db.exists()


def test_missing_storage_refuses(tmp_path):
    with pytest.raises(BackupError, match="Attach"):
        Backups(f"sqlite:///{tmp_path / 'a.db'}", str(tmp_path / "nope")).restore()
    with pytest.raises(BackupError, match="SQLite"):
        Backups("postgresql://h/db", str(tmp_path))


def test_empty_storage_starts_empty_and_existing_database_is_kept(env):
    b, con, bucket, tmp = env
    assert Backups(f"sqlite:///{tmp / 'new.db'}", str(bucket)).restore() is False
    add(con, "ann")
    b.backup()
    assert b.restore() is False  # a local database wins


def test_interrupted_jobs_can_be_started_again(env):
    b, con, _, _ = env
    add(con, "ann", status="running")
    add(con, "bob")
    con.cursor().execute("UPDATE players SET analysis_status='running' WHERE username='bob'")
    con.commit()
    eng = make_engine(f"sqlite:///{b.db}")
    assert mark_interrupted_jobs(eng) == 2
    assert mark_interrupted_jobs(eng) == 0
    rows = con.cursor().execute("SELECT username, import_status, import_error, analysis_status, analysis_error FROM players ORDER BY 1").fetchall()
    assert [tuple(r) for r in rows] == [("ann", "error", INTERRUPTED, "idle", None), ("bob", "done", None, "error", INTERRUPTED)]
    eng.dispose()


def test_deletion_leaves_no_trace_in_backups(env):
    b, con, bucket, tmp = env
    add(con, "secret-player")
    b.backup()
    add(con, "ann")
    b.backup()
    con.cursor().execute("DELETE FROM players WHERE username='secret-player'")
    con.commit()
    b.after_delete()
    assert len(b.files()) == 1
    assert b"secret-player" not in gzip.decompress(b.files()[0].read_bytes())
    assert restored(bucket, tmp) == {"ann": "done"}


def test_failed_purge_is_retried(env, monkeypatch):
    b, con, bucket, _ = env
    add(con, "ann")
    b.backup()
    monkeypatch.setattr(backup_svc, "_discard", lambda p: False)
    b.after_delete()
    assert not b.ok and len(b.files()) == 2
    monkeypatch.undo()
    b.backup()
    assert b.ok and len(b.files()) == 1


def test_deletion_during_a_purge_gets_its_own(env, monkeypatch):
    b, con, bucket, _ = env
    add(con, "ann")
    write = b._write

    def write_while_another_deletion_lands():
        out = write()
        b._purge_pending = True
        return out

    monkeypatch.setattr(b, "_write", write_while_another_deletion_lands)
    b.after_delete()
    assert b._purge_pending


def test_failed_write_keeps_the_old_backup(env, monkeypatch):
    b, con, bucket, tmp = env
    add(con, "ann")
    b.backup()
    add(con, "bob")
    monkeypatch.setattr(backup_svc, "_unpack", lambda *a: (_ for _ in ()).throw(OSError("bucket down")))
    b._try_backup()
    assert not b.ok and len(b.files()) == 1
    monkeypatch.undo()
    assert b.backup() and restored(bucket, tmp) == {"ann": "done", "bob": "done"}


def test_prune_keeps_newest_and_one_per_day(env):
    b, con, bucket, _ = env
    for day in range(1, 11):
        for h in (1, 2):
            (bucket / f"chessapp-202001{day:02}T{h:02}0000000000.db.gz").write_bytes(b"x")
    (bucket / "notes.txt").write_text("mine")
    b.backup(force=True)
    names = [p.name for p in b.files()]
    assert len(names) == 5 + 4  # newest 5 (3 days), then the newest of each of 4 older days: 7 days in all
    assert "chessapp-20200104T020000000000.db.gz" not in names
    assert (bucket / "notes.txt").exists()


def test_background_thread_and_shutdown(env):
    b, con, bucket, tmp = env
    b.start()
    add(con, "late")
    b.stop()
    assert b.ok and restored(bucket, tmp) == {"late": "done"}


def test_delete_route_triggers_purge(client, monkeypatch):
    calls = []
    monkeypatch.setattr(backup_svc, "after_delete", lambda: calls.append(1))
    assert client.delete("/players/testplayer").status_code == 204
    assert calls == [1]


def test_web_app_routes(tmp_path):
    (tmp_path / "index.html").write_text("<p>app</p>")
    (tmp_path / "a.js").write_text("1")
    (tmp_path.parent / "secret.txt").write_text("no")
    app = FastAPI()

    @app.get("/health")
    def health():
        return {"ok": True}

    app.mount("/", WebApp(directory=tmp_path, html=True))
    c = TestClient(app)
    assert c.get("/health").json() == {"ok": True}
    for page in ("/", "/twin", "/game?id=3"):
        assert c.get(page).text == "<p>app</p>"
    assert c.get("/twin").headers["cache-control"] == "no-cache"
    assert c.get("/a.js").text == "1"
    for missing in ("/gone.js", "/players/x/nope", "/%2e%2e/secret.txt"):
        assert c.get(missing).status_code == 404
    assert c.post("/twin").status_code == 405


def test_deleting_again_soon_waits_for_the_next_purge(env, monkeypatch):
    b, con, bucket, _ = env
    add(con, "ann")
    b.after_delete()
    add(con, "bob")
    b.backup()
    b.after_delete()
    assert len(b.files()) == 2 and b._purge_pending  # not a full purge for every deletion
    monkeypatch.setattr(backup_svc, "PURGE_EVERY_S", 0)
    b.backup()  # the background thread, when it is due
    assert len(b.files()) == 1 and not b._purge_pending
