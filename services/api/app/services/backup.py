"""Database backups for hosts whose disk is wiped on restart (Hugging Face Spaces).

The live SQLite file stays on local disk. Snapshots go to `backup_dir`, a mounted storage bucket, and
the newest good one is restored at startup when there is no local database.

Bucket mounts are not ordinary disks: files are best written once, front to back, and renames may not
work. So every snapshot is a new file, never an overwrite or rename, and it is gzipped so that a half-written
one fails its checksum and is skipped. Snapshots use VACUUM INTO, which also leaves out the leftover
bytes of deleted rows. Deleting a player takes a fresh snapshot and removes every older one, so a
restore can't bring the player back.
"""

import gzip
import logging
import re
import shutil
import sqlite3
import tempfile
import threading
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.engine import make_url

log = logging.getLogger(__name__)

NAME = re.compile(r"^chessapp-(\d{8})T\d{12}\.db\.gz$")
KEEP_NEWEST = 5
KEEP_DAYS = 7
PURGE_EVERY_S = 600  # so that nobody can keep the server busy by deleting things


class BackupError(RuntimeError):
    pass


class Backups:
    def __init__(self, database_url: str, directory: str, interval_s: float = 300):
        url = make_url(database_url)
        if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
            raise BackupError("CHESSAPP_BACKUP_DIR only works with a SQLite database file.")
        self.db = Path(url.database)
        self.dir = Path(directory)
        self.interval_s = interval_s
        self.ok = False
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._watch: sqlite3.Connection | None = None
        self._saved_version: int | None = None
        self._purge_pending = False
        self._last_name = ""
        self._last_purge = float("-inf")

    def files(self) -> list[Path]:
        """Snapshots, newest first."""
        return sorted((p for p in self.dir.iterdir() if NAME.match(p.name)), reverse=True)

    # Startup

    def restore(self) -> bool:
        """Put the newest good snapshot in place if there is no local database.

        Refuses to continue if the storage is missing or no snapshot can be read: starting empty
        would look like data loss, and the new empty snapshots would push out the old ones.
        """
        if not self.dir.is_dir():
            raise BackupError(f"Backup storage {self.dir} isn't there. Attach the storage bucket at that path.")
        if self.db.exists() and self.db.stat().st_size:
            return False
        files = self.files()
        if not files:
            log.info("No backups yet: starting with an empty database.")
            return False
        self.db.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.db.with_name(self.db.name + ".restoring")
        for f in files:
            try:
                _unpack(f, tmp)
            except (OSError, EOFError, sqlite3.Error, BackupError) as exc:
                log.warning("Skipping unreadable backup %s: %s", f.name, exc)
                continue
            for suffix in ("-wal", "-shm"):
                self.db.with_name(self.db.name + suffix).unlink(missing_ok=True)
            tmp.replace(self.db)
            log.info("Restored the database from %s.", f.name)
            return True
        tmp.unlink(missing_ok=True)
        raise BackupError(f"None of the {len(files)} backups in {self.dir} can be read; not starting with an empty database.")

    def start(self) -> None:
        """Take a first snapshot (so broken storage shows up at once), then keep going in the background."""
        self.backup(force=True)
        self._thread = threading.Thread(target=self._run, name="backups", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=30)
        self._last_purge = float("-inf")  # a purge that was waiting is done now
        self._try_backup()
        with self._lock:
            if self._watch:
                self._watch.close()
                self._watch = None

    def _run(self) -> None:
        while not self._stop.wait(self.interval_s):
            self._try_backup()

    def _try_backup(self, **kw) -> None:
        try:
            self.backup(**kw)
        except Exception:  # keep the app and the schedule running; /health reports it
            self.ok = False
            log.exception("Backup failed; will try again.")

    # Snapshots

    def after_delete(self) -> None:
        """Replace all snapshots with one made after the deletion: at once, or within PURGE_EVERY_S of the last
        time. Done by the background thread if it can't be now, and retried if it fails."""
        self._purge_pending = True
        if self._purge_due():
            self._try_backup()

    def _purge_due(self) -> bool:
        return self._purge_pending and time.monotonic() - self._last_purge >= PURGE_EVERY_S

    def backup(self, force: bool = False) -> Path | None:
        """Save a snapshot if anything changed since the last one."""
        with self._lock:
            if self._watch is None:
                self._watch = sqlite3.connect(self.db, check_same_thread=False)
            # Changes whenever another connection commits. Read before the snapshot, so a commit during
            # the snapshot counts as a change next time.
            version = self._watch.execute("PRAGMA data_version").fetchone()[0]
            purge = self._purge_due()
            if version == self._saved_version and not purge and not force:
                return None
            # Cleared before the snapshot: a deletion that lands during it sets this again and gets its own purge.
            if purge:
                self._purge_pending = False
            try:
                out = self._write()
                self._saved_version = version
                self._prune(out, everything=purge)
            except BaseException:
                self._purge_pending = self._purge_pending or purge
                raise
            if purge:
                self._last_purge = time.monotonic()
            self.ok = True
            return out

    def _next_path(self) -> Path:
        newest = max([self._last_name, *(p.name for p in self.files())])
        name = f"chessapp-{datetime.now(UTC):%Y%m%dT%H%M%S%f}.db.gz"
        if name <= newest:
            raise BackupError("The clock is behind the newest backup.")
        self._last_name = name
        return self.dir / name

    def _write(self) -> Path:
        out = self._next_path()
        with tempfile.TemporaryDirectory() as td:
            snap = Path(td) / "snapshot.db"
            with closing(sqlite3.connect(self.db, timeout=30)) as con:
                con.execute("VACUUM INTO ?", (str(snap),))
            packed = Path(td) / "snapshot.db.gz"
            with snap.open("rb") as src, gzip.open(packed, "wb", compresslevel=3) as dst:
                shutil.copyfileobj(src, dst)
            try:
                with packed.open("rb") as src, out.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
                _unpack(out, Path(td) / "check.db")  # read it back before older ones may go
            except BaseException:
                _discard(out)
                raise
        return out

    def _prune(self, newest: Path, everything: bool) -> None:
        files = self.files()
        if everything:
            keep = {newest.name}
        else:
            keep = {newest.name, *(p.name for p in files[:KEEP_NEWEST])}
            days: dict[str, str] = {}
            for p in files:
                days.setdefault(NAME.match(p.name).group(1), p.name)  # newest of each day
            keep |= {days[d] for d in sorted(days, reverse=True)[:KEEP_DAYS]}
        failed = [p.name for p in files if p.name not in keep and not _discard(p)]
        if failed and everything:
            raise BackupError(f"Could not remove old backups: {', '.join(failed)}")


def _discard(path: Path) -> bool:
    """Remove a file; if the storage refuses, empty it instead (an empty file never restores)."""
    try:
        path.unlink(missing_ok=True)
        return True
    except OSError:
        pass
    try:
        path.write_bytes(b"")
        return True
    except OSError:
        log.warning("Could not remove %s", path.name)
        return False


def _unpack(src: Path, dst: Path) -> None:
    if src.stat().st_size == 0:
        raise BackupError("empty file")
    with gzip.open(src, "rb") as f, dst.open("wb") as out:
        shutil.copyfileobj(f, out)  # checks the gzip checksum at the end
    with closing(sqlite3.connect(dst)) as con:
        result = con.execute("PRAGMA quick_check").fetchone()[0]
    if result != "ok":
        raise BackupError(f"damaged database: {result}")


# The running app's backups; None when backups are off.
current: Backups | None = None


def after_delete() -> None:
    if current:
        current.after_delete()
