"""Snapshots of the database, pruning, and restoring one (ADR-001 decision 8).

Everything here is synthetic and stays inside the test's temporary directory.
"""

import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import Engine, func, select

from ultra_instinct import cli
from ultra_instinct.storage import backup, database, ledger, schema
from ultra_instinct.storage.backup import BackupError
from ultra_instinct.storage.schema import BriefingStatus, Cadence, Stage, StageStatus

NOW = datetime(2026, 12, 14, 8, 15, 30, tzinfo=UTC)
DAY = date(2026, 12, 14)
HASH = "a" * 64


@pytest.fixture
def live(tmp_path: Path) -> Path:
    path = tmp_path / "data" / "ultra_instinct.sqlite3"
    path.parent.mkdir()
    return path


@pytest.fixture
def engine(live: Path) -> Iterator[Engine]:
    engine = database.create_database_engine(live)
    database.upgrade(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def snapshots(tmp_path: Path) -> Path:
    return tmp_path / "snapshots"


def a_run(engine: Engine, day: date = DAY, *, complete: bool = True) -> int:
    """One synthetic run with two stage results."""
    started = ledger.start_run(
        engine,
        cadence=Cadence.DAILY,
        local_date=day,
        timezone="America/New_York",
        application_version="0.0.0",
        configuration_hash=HASH,
        clock=lambda: NOW,
    )
    for stage, status in (
        (Stage.COLLECT, StageStatus.SUCCEEDED),
        (Stage.SCREEN, StageStatus.SKIPPED),
    ):
        ledger.record_stage(
            engine,
            run_id=started.run_id,
            stage=stage,
            status=status,
            started_at=NOW,
            ended_at=NOW + timedelta(milliseconds=1200),
            counts={"items": 3},
            reason="real_data_off" if status is StageStatus.SKIPPED else None,
        )
    if complete:
        ledger.complete_run(
            engine,
            run_id=started.run_id,
            briefing_status=BriefingStatus.DEGRADED,
            clock=lambda: NOW,
        )
    return started.run_id


def count(path: Path, table: str) -> int:
    with closing(sqlite3.connect(path)) as connection:
        return int(connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0])  # noqa: S608


def names(directory: Path) -> list[str]:
    return sorted(path.name for path in directory.iterdir())


def stamp(days_ago: int) -> str:
    return backup.snapshot_name(NOW - timedelta(days=days_ago))


# --- a snapshot -------------------------------------------------------------------------------


def test_a_snapshot_is_a_checked_copy_named_for_when_it_was_taken(
    engine: Engine, live: Path, snapshots: Path
) -> None:
    a_run(engine)
    made = backup.snapshot(live, snapshots, now=NOW)
    assert made.path == snapshots / "ultra_instinct-20261214T081530Z.sqlite3"
    assert names(snapshots) == [made.path.name]  # no working file is left
    assert made.size == made.path.stat().st_size > 0
    assert len(made.sha256) == 64
    assert made.revision == database.head_revision()
    assert backup.verify(made.path) == made
    assert (count(made.path, "runs"), count(made.path, "stage_results")) == (1, 2)


def test_the_name_is_in_utc_whatever_zone_the_time_was_given_in() -> None:
    eastern = datetime.fromisoformat("2026-12-14T03:15:30-05:00")
    assert backup.snapshot_name(eastern) == "ultra_instinct-20261214T081530Z.sqlite3"
    assert backup.taken_at("ultra_instinct-20261214T081530Z.sqlite3") == NOW
    with pytest.raises(ValueError, match="time zone"):
        backup.snapshot_name(datetime(2026, 12, 14, 8, 15, 30))


def test_a_snapshot_is_one_file_with_no_write_ahead_log(
    engine: Engine, live: Path, snapshots: Path
) -> None:
    a_run(engine)
    made = backup.snapshot(live, snapshots, now=NOW)
    with closing(sqlite3.connect(made.path)) as connection:
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    assert names(snapshots) == [made.path.name]
    # The live database is untouched and still in WAL mode.
    with engine.connect() as connection:
        assert database.settings(connection)["journal_mode"] == "wal"


def test_a_snapshot_taken_during_a_write_is_consistent(
    engine: Engine, live: Path, snapshots: Path
) -> None:
    a_run(engine, date(2026, 12, 13))
    # A run is part-way through a write transaction: a run row and one of its stage
    # results are written and not yet committed.
    with engine.begin() as writing:
        run_id = writing.execute(
            schema.runs.insert()
            .values(
                cadence="daily",
                local_date=DAY,
                timezone="America/New_York",
                attempt=1,
                started_at=NOW,
                status="running",
                application_version="0.0.0",
                configuration_hash=HASH,
            )
            .returning(schema.runs.c.id)
        ).scalar_one()
        writing.execute(
            schema.stage_results.insert().values(
                run_id=run_id,
                attempt=1,
                stage="collect",
                status="succeeded",
                started_at=NOW,
                ended_at=NOW,
                duration_ms=0,
                counts="{}",
            )
        )
        during = backup.snapshot(live, snapshots, now=NOW)  # does not wait and does not fail
    # The snapshot is whole and holds the last committed state: none of the half-done write.
    assert backup.verify(during.path) == during
    assert (count(during.path, "runs"), count(during.path, "stage_results")) == (1, 2)
    # The write itself was not disturbed, and the next snapshot has all of it.
    after = backup.snapshot(live, snapshots, now=NOW + timedelta(seconds=1))
    assert (count(after.path, "runs"), count(after.path, "stage_results")) == (2, 3)


def test_a_snapshot_does_not_change_the_database(
    engine: Engine, live: Path, snapshots: Path
) -> None:
    a_run(engine)
    before = ledger.read_run(engine, cadence=Cadence.DAILY, local_date=DAY)
    backup.snapshot(live, snapshots, now=NOW)
    assert ledger.read_run(engine, cadence=Cadence.DAILY, local_date=DAY) == before
    a_run(engine, date(2026, 12, 15))  # and it can still be written to


# --- restoring --------------------------------------------------------------------------------


def test_a_restore_reproduces_the_ledger(
    engine: Engine, live: Path, snapshots: Path, tmp_path: Path
) -> None:
    days = [date(2026, 12, 12), date(2026, 12, 13), DAY]
    a_run(engine, days[0])
    a_run(engine, days[1], complete=False)
    a_run(engine, days[2])
    original = [ledger.read_run(engine, cadence=Cadence.DAILY, local_date=day) for day in days]
    assert all(record is not None for record in original)
    made = backup.snapshot(live, snapshots, now=NOW)
    # The live database is lost.
    engine.dispose()
    shutil.rmtree(live.parent)

    # The restore steps in docs/operations/backup-and-restore.md: check the snapshot, copy
    # it into an empty data directory under the database's name, and open it.
    backup.verify(made.path)
    restored_path = tmp_path / "data-restored" / live.name
    restored_path.parent.mkdir()
    shutil.copyfile(made.path, restored_path)
    restored = database.create_database_engine(restored_path)
    try:
        database.upgrade(restored)  # nothing to do: it is already at the head revision
        assert database.current_revision(restored) == database.head_revision()
        found = [ledger.read_run(restored, cadence=Cadence.DAILY, local_date=day) for day in days]
        assert found == original
        with database.reading(restored) as connection:
            assert (
                connection.execute(select(func.count()).select_from(schema.runs)).scalar_one() == 3
            )
            # It is the application's database again: WAL, foreign keys on.
            assert database.settings(connection)["journal_mode"] == "wal"
            assert database.settings(connection)["foreign_keys"] == 1
        # And the ledger carries on from where the snapshot left it: a completed day is
        # not run again, and a new day can be.
        again = ledger.start_run(
            restored,
            cadence=Cadence.DAILY,
            local_date=DAY,
            timezone="America/New_York",
            application_version="0.0.0",
            configuration_hash=HASH,
            clock=lambda: NOW,
        )
        assert not again.proceed
        a_run(restored, date(2026, 12, 15))
    finally:
        restored.dispose()
    # The snapshot was only read.
    assert backup.verify(made.path) == made


# --- what is kept -----------------------------------------------------------------------------


def test_older_snapshots_beyond_the_limit_are_removed_and_nothing_else_is(
    engine: Engine, live: Path, snapshots: Path
) -> None:
    a_run(engine)
    for days_ago in range(5):
        backup.snapshot(live, snapshots, now=NOW - timedelta(days=days_ago))
    others = [
        "notes.txt",
        "ultra_instinct.sqlite3",  # a copy someone made by hand
        "ultra_instinct-20200101T000000Z.sqlite3.age",  # an encrypted copy of an old one
        "ultra_instinct-20200101T000000Z.sqlite3.bak",
        "ai_briefing-20200101T000000Z-until-20200115T000000Z.sqlite3",
        "ultra_instinct-2020-01-01.sqlite3",
        "ultra_instinct-20209999T999999Z.sqlite3",  # the shape, but not a time
        "prefix-ultra_instinct-20200101T000000Z.sqlite3",
    ]
    for name in others:
        (snapshots / name).write_text("not ours", encoding="utf-8")
    (snapshots / "ultra_instinct-20200101T000000Z.sqlite3").mkdir()  # a directory, not a file

    removed = backup.prune(snapshots, keep=3)

    assert [path.name for path in removed] == [stamp(4), stamp(3)]  # the two oldest
    kept = {stamp(0), stamp(1), stamp(2)}
    assert set(names(snapshots)) == kept | set(others) | {"ultra_instinct-20200101T000000Z.sqlite3"}
    for name in others:
        assert (snapshots / name).read_text(encoding="utf-8") == "not ours"
    for name in kept:
        backup.verify(snapshots / name)
    # Nothing more goes on a second pass.
    assert backup.prune(snapshots, keep=3) == []


def test_fewer_snapshots_than_the_limit_are_all_kept(
    engine: Engine, live: Path, snapshots: Path
) -> None:
    for days_ago in range(3):
        backup.snapshot(live, snapshots, now=NOW - timedelta(days=days_ago))
    assert backup.prune(snapshots) == []
    assert backup.prune(snapshots, keep=3) == []
    assert len(names(snapshots)) == 3
    assert backup.KEEP == 14


def test_at_least_one_snapshot_is_always_kept(snapshots: Path) -> None:
    with pytest.raises(ValueError, match="at least one"):
        backup.prune(snapshots, keep=0)
    assert backup.prune(snapshots / "missing") == []


def test_working_files_left_by_an_interrupted_snapshot_are_cleared(
    engine: Engine, live: Path, snapshots: Path
) -> None:
    made = backup.snapshot(live, snapshots, now=NOW)
    left = [f".{stamp(1)}.4242.tmp", f".{stamp(1)}.4242.tmp-journal"]
    kept = [".hidden", f"{stamp(1)}.tmp", f".{stamp(1)}.tmp"]
    for name in left + kept:
        (snapshots / name).write_text("x", encoding="utf-8")
    assert [path.name for path in backup.clear_abandoned(snapshots)] == sorted(left)
    assert names(snapshots) == sorted([made.path.name, *kept])
    assert backup.clear_abandoned(snapshots / "missing") == []


# --- what is refused --------------------------------------------------------------------------


def test_a_missing_database_is_refused_and_nothing_is_written(live: Path, snapshots: Path) -> None:
    with pytest.raises(BackupError, match="does not exist"):
        backup.snapshot(live, snapshots, now=NOW)
    assert not snapshots.exists()
    assert not live.exists()  # and no empty database was created by trying


def test_the_databases_own_directory_is_refused(engine: Engine, live: Path) -> None:
    before = names(live.parent)
    with pytest.raises(BackupError, match="own directory"):
        backup.snapshot(live, live.parent, now=NOW)
    assert names(live.parent) == before


def test_a_file_that_is_not_a_database_is_refused_and_leaves_nothing(
    live: Path, snapshots: Path
) -> None:
    live.write_text("this is not a database, however it is named", encoding="utf-8")
    with pytest.raises(BackupError):
        backup.snapshot(live, snapshots, now=NOW)
    assert names(snapshots) == []


def test_a_database_that_is_not_this_applications_is_refused(live: Path, snapshots: Path) -> None:
    with closing(sqlite3.connect(live)) as connection:
        connection.execute("CREATE TABLE something (id INTEGER PRIMARY KEY)")
        connection.commit()
    with pytest.raises(BackupError, match="not an Ultra Instinct database"):
        backup.snapshot(live, snapshots, now=NOW)
    assert names(snapshots) == []


def test_a_damaged_snapshot_does_not_verify(engine: Engine, live: Path, snapshots: Path) -> None:
    a_run(engine)
    made = backup.snapshot(live, snapshots, now=NOW)
    whole = made.path.read_bytes()
    cut = snapshots / "cut.sqlite3"
    cut.write_bytes(whole[: len(whole) // 2])
    with pytest.raises(BackupError):
        backup.verify(cut)
    scrambled = snapshots / "scrambled.sqlite3"
    scrambled.write_bytes(whole[:100] + bytes(len(whole) - 100))
    with pytest.raises(BackupError):
        backup.verify(scrambled)
    with pytest.raises(BackupError, match="does not exist"):
        backup.verify(snapshots / "missing.sqlite3")
    assert backup.verify(made.path) == made  # verifying changes nothing


def test_a_snapshot_taken_before_an_upgrade_is_still_a_good_snapshot(
    live: Path, snapshots: Path
) -> None:
    engine = database.create_database_engine(live)
    try:
        database.upgrade(engine, "0001_runs_and_stage_results")
        made = backup.snapshot(live, snapshots, now=NOW)
    finally:
        engine.dispose()
    assert made.revision == "0001_runs_and_stage_results"


def test_errors_name_the_file_and_not_where_it_is(live: Path, snapshots: Path) -> None:
    with pytest.raises(BackupError) as caught:
        backup.verify(snapshots / "missing.sqlite3")
    assert "missing.sqlite3" in str(caught.value)
    assert str(snapshots) not in str(caught.value)


# --- the command ------------------------------------------------------------------------------


def test_the_directory_comes_from_the_argument_then_the_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv(backup.BACKUP_ENV, raising=False)
    with pytest.raises(BackupError, match=backup.BACKUP_ENV):
        backup.backup_directory()
    monkeypatch.setenv(backup.BACKUP_ENV, str(tmp_path / "from-env"))
    assert backup.backup_directory() == tmp_path / "from-env"
    assert backup.backup_directory(tmp_path / "given") == tmp_path / "given"


def test_the_command_writes_a_snapshot_and_reports_it(
    engine: Engine,
    live: Path,
    snapshots: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    a_run(engine)
    monkeypatch.setenv(database.DATABASE_ENV, str(live))
    monkeypatch.setenv(backup.BACKUP_ENV, str(snapshots))
    snapshots.mkdir()
    (snapshots / f".{stamp(1)}.4242.tmp").write_text("x", encoding="utf-8")

    assert cli.main(["backup"]) == 0

    (made,) = names(snapshots)
    assert backup.taken_at(made) is not None
    checked = backup.verify(snapshots / made)
    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out.splitlines() == [
        f"snapshot: {made}",
        f"size: {checked.size} bytes",
        f"sha256: {checked.sha256}",
        f"schema revision: {database.head_revision()}",
        "older snapshots removed: 0",
        "abandoned working files removed: 1",
    ]
    # The report names the file and not where it is.
    assert str(snapshots) not in captured.out


def test_the_command_keeps_the_fixed_number(
    engine: Engine,
    live: Path,
    snapshots: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(database.DATABASE_ENV, str(live))
    monkeypatch.setenv(backup.BACKUP_ENV, str(snapshots))
    for days_ago in range(1, backup.KEEP + 3):
        backup.snapshot(live, snapshots, now=datetime.now(UTC) - timedelta(days=days_ago))
    (snapshots / "notes.txt").write_text("kept", encoding="utf-8")

    assert cli.main(["backup"]) == 0

    assert "older snapshots removed: 3" in capsys.readouterr().out
    left = names(snapshots)
    assert len(left) == backup.KEEP + 1
    assert "notes.txt" in left


@pytest.mark.parametrize("problem", ["no directory", "no database", "own directory"])
def test_the_command_fails_plainly_and_writes_nothing(
    problem: str,
    live: Path,
    snapshots: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(database.DATABASE_ENV, str(live))
    monkeypatch.setenv(backup.BACKUP_ENV, str(snapshots))
    if problem == "no directory":
        monkeypatch.delenv(backup.BACKUP_ENV)
    if problem == "own directory":
        engine = database.create_database_engine(live)
        database.upgrade(engine)
        engine.dispose()
        monkeypatch.setenv(backup.BACKUP_ENV, str(live.parent))

    assert cli.main(["backup"]) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("ultra-instinct backup: failed: ")
    assert captured.err.count("\n") == 1
    assert not snapshots.exists()
    assert str(live.parent) not in captured.err
