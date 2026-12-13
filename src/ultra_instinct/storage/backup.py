"""Consistent snapshots of the database (ADR-001 decision 8). Ported from AI Briefing's
``storage/backup.py`` and reduced.

A snapshot is made with SQLite's own online backup, which copies one consistent view of
the database while it is in WAL mode, even while a run is writing: what a writer has not
committed is not in the copy. The copy goes to a temporary name in the snapshot directory
and is renamed into place only after it has been checked, so the directory never holds a
snapshot that is partial or does not open.

A snapshot is one ordinary file: it is switched out of WAL mode before it is closed, so
there is no ``-wal`` or ``-shm`` file to copy with it.

A fixed number of snapshots is kept. Only files this module named are ever removed.

AI Briefing also leaves text out of a snapshot when its retention would end within the
snapshot's lifetime. That part is not ported: this database holds identifiers, hashes,
counts and decisions, never item text (ADR-002), so a snapshot has nothing to withhold.
It is still private data; ``docs/operations/backup-and-restore.md`` says how to treat it.

Restoring is deliberately not a command: nothing here ever writes to the live database.
"""

import hashlib
import os
import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

BACKUP_ENV = "ULTRA_INSTINCT_BACKUP"
# How many snapshots are kept. With one snapshot a day, two weeks.
KEEP = 14
PREFIX = "ultra_instinct-"
SUFFIX = ".sqlite3"
STAMP = "%Y%m%dT%H%M%SZ"
# Only files with exactly this shape were written here, and only they are ever removed.
SNAPSHOT_NAME = re.compile(r"ultra_instinct-(\d{8}T\d{6}Z)\.sqlite3")
# The working file of a snapshot being made, and SQLite's own companions to it.
WORKING_NAME = re.compile(r"\.ultra_instinct-\d{8}T\d{6}Z\.sqlite3\.\d+\.tmp(-journal|-wal|-shm)?")
_CHUNK = 1 << 20


class BackupError(RuntimeError):
    """The snapshot was not made, or a snapshot is not usable."""


@dataclass(frozen=True)
class Snapshot:
    path: Path
    size: int
    sha256: str
    revision: str


def backup_directory(explicit: str | os.PathLike[str] | None = None) -> Path:
    """Where snapshots go: the argument, else ``ULTRA_INSTINCT_BACKUP``.

    A deployment fact, so it comes from the environment and not from ``config/``. There
    is no default: a snapshot beside the database it copies protects nothing.
    """
    chosen = explicit or os.environ.get(BACKUP_ENV)
    if not chosen:
        raise BackupError(f"no snapshot directory is set: {BACKUP_ENV} is empty or missing")
    return Path(chosen)


def snapshot_name(now: datetime) -> str:
    if now.tzinfo is None:
        raise ValueError("the time must have a time zone")
    return f"{PREFIX}{now.astimezone(UTC).strftime(STAMP)}{SUFFIX}"


def taken_at(name: str) -> datetime | None:
    """When a snapshot was taken, from its name; ``None`` if the name is not one of ours."""
    match = SNAPSHOT_NAME.fullmatch(name)
    if match is None:
        return None
    try:
        return datetime.strptime(match.group(1), STAMP).replace(tzinfo=UTC)
    except ValueError:
        return None


@contextmanager
def _read_only(path: Path) -> Iterator[sqlite3.Connection]:
    try:
        connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    except sqlite3.Error as error:
        raise BackupError(f"{path.name} cannot be opened: {type(error).__name__}") from error
    with closing(connection):
        yield connection


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def verify(path: Path) -> Snapshot:
    """Check that a snapshot is a whole Ultra Instinct database, and say what it is.

    Opens the file read-only and never changes it. Raises :class:`BackupError` if it is
    missing, damaged or not one of this application's databases. The schema revision is
    reported, not required to be the newest: a snapshot taken before an upgrade is still a
    good snapshot, and the restore steps say what to do with one.
    """
    if not path.is_file():
        raise BackupError(f"{path.name} does not exist")
    try:
        with _read_only(path) as connection:
            problems = [row[0] for row in connection.execute("PRAGMA integrity_check")]
            if problems != ["ok"]:
                raise BackupError(f"{path.name} is damaged: {len(problems)} problem(s) found")
            if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise BackupError(f"{path.name} is damaged: a row refers to one that is missing")
            try:
                rows = connection.execute("SELECT version_num FROM alembic_version").fetchall()
            except sqlite3.Error as error:
                raise BackupError(f"{path.name} is not an Ultra Instinct database") from error
    except sqlite3.Error as error:
        # A truncated or foreign file fails here, on the first read.
        raise BackupError(
            f"{path.name} is not a readable database: {type(error).__name__}"
        ) from error
    if len(rows) != 1:
        raise BackupError(f"{path.name} is not an Ultra Instinct database")
    return Snapshot(
        path=path, size=path.stat().st_size, sha256=_digest(path), revision=str(rows[0][0])
    )


def snapshot(database: Path, directory: Path, *, now: datetime) -> Snapshot:
    """Write a checked snapshot of ``database`` into ``directory`` and return it.

    Safe while a run is writing: the copy is the last committed state. If anything fails,
    no file is left behind and :class:`BackupError` is raised.
    """
    if not database.is_file():
        raise BackupError("the database does not exist")
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise BackupError(
            f"the snapshot directory cannot be created: {type(error).__name__}"
        ) from error
    if directory.resolve() == database.resolve().parent:
        raise BackupError("the snapshot directory must not be the database's own directory")
    target = directory / snapshot_name(now)
    temporary = directory / f".{target.name}.{os.getpid()}.tmp"
    try:
        with _read_only(database) as source, closing(sqlite3.connect(temporary)) as copy:
            source.backup(copy)
            # One file, readable anywhere: no write-ahead log to carry with it.
            copy.execute("PRAGMA journal_mode = DELETE")
        with open(temporary, "r+b") as handle:
            os.fsync(handle.fileno())
        verify(temporary)
        os.replace(temporary, target)
    except (sqlite3.Error, OSError) as error:
        raise BackupError(f"the snapshot was not made: {type(error).__name__}") from error
    finally:
        for suffix in ("", "-journal", "-wal", "-shm"):
            Path(f"{temporary}{suffix}").unlink(missing_ok=True)
    return verify(target)


def prune(directory: Path, keep: int = KEEP) -> list[Path]:
    """Remove all but the newest ``keep`` snapshots this module wrote, and return the ones
    removed. A snapshot's age is the time in its name. Any other file is left alone."""
    if keep < 1:
        raise ValueError("at least one snapshot is kept")
    if not directory.is_dir():
        return []
    ours = sorted(
        (path for path in directory.iterdir() if taken_at(path.name) and path.is_file()),
        key=lambda path: path.name,
    )
    removed = ours[:-keep]
    for path in removed:
        path.unlink()
    return removed


def clear_abandoned(directory: Path) -> list[Path]:
    """Remove working files left by a snapshot that was interrupted, and return them.

    Use one snapshot directory per database, and do not run two backups at once.
    """
    removed: list[Path] = []
    if not directory.is_dir():
        return removed
    for path in sorted(directory.iterdir()):
        if WORKING_NAME.fullmatch(path.name) and path.is_file():
            path.unlink()
            removed.append(path)
    return removed
