"""The first migration builds the schema, can be undone, and matches the schema module;
every connection has the settings ADR-001 requires.

Ported from AI Briefing's ``tests/storage/test_migrations.py``.
"""

import re
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import CheckConstraint, Engine, inspect, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError, OperationalError

from ultra_instinct.storage import database, ledger, schema
from ultra_instinct.storage.schema import Cadence

REPO_ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS = REPO_ROOT / "migrations"
FIRST = "0001_runs_and_stage_results"
SECOND = "0002_model_calls"
HEAD = "0003_screening_decisions"
REVISIONS = (FIRST, SECOND, HEAD)
DAY = date(2026, 12, 14)


@pytest.fixture
def database_file(tmp_path: Path) -> Path:
    path = tmp_path / "data" / "test.sqlite3"
    path.parent.mkdir(parents=True)
    return path


@pytest.fixture
def empty_engine(database_file: Path) -> Iterator[Engine]:
    engine = database.create_database_engine(database_file)
    yield engine
    engine.dispose()


@pytest.fixture
def engine(empty_engine: Engine) -> Engine:
    database.upgrade(empty_engine)
    return empty_engine


def tables(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def test_an_empty_database_upgrades_to_the_head_revision(empty_engine: Engine) -> None:
    assert database.current_revision(empty_engine) is None
    database.upgrade(empty_engine)
    assert database.current_revision(empty_engine) == database.head_revision() == HEAD
    assert tables(empty_engine) == {*schema.metadata.tables, "alembic_version"}
    assert set(schema.metadata.tables) == {
        "runs",
        "stage_results",
        "model_calls",
        "screening_decisions",
    }


def test_upgrade_then_downgrade_leaves_an_empty_database(empty_engine: Engine) -> None:
    database.upgrade(empty_engine)
    database.downgrade(empty_engine, "base")
    assert tables(empty_engine) == {"alembic_version"}
    assert database.current_revision(empty_engine) is None
    # And it can be built again from there.
    database.upgrade(empty_engine)
    assert tables(empty_engine) == {*schema.metadata.tables, "alembic_version"}


def test_each_revision_can_be_stepped_down_and_up_again(engine: Engine) -> None:
    database.downgrade(engine, SECOND)
    assert database.current_revision(engine) == SECOND
    assert tables(engine) == {"runs", "stage_results", "model_calls", "alembic_version"}
    database.downgrade(engine, FIRST)
    assert database.current_revision(engine) == FIRST
    assert tables(engine) == {"runs", "stage_results", "alembic_version"}
    database.upgrade(engine)
    assert database.current_revision(engine) == HEAD
    assert tables(engine) == {*schema.metadata.tables, "alembic_version"}


def test_upgrading_twice_changes_nothing(engine: Engine) -> None:
    before = tables(engine)
    database.upgrade(engine)
    assert tables(engine) == before


def test_the_migrated_database_matches_the_schema_module(engine: Engine) -> None:
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"render_as_batch": True})
        differences = compare_metadata(context, schema.metadata)
    assert differences == []


def test_the_migrated_constraints_are_the_ones_the_schema_module_defines(engine: Engine) -> None:
    # Autogenerate does not compare check constraints on SQLite, so compare them here.
    inspector = inspect(engine)
    for name, table in schema.metadata.tables.items():
        found = {c["name"]: c["sqltext"] for c in inspector.get_check_constraints(name)}
        expected = {
            str(c.name): str(c.sqltext) for c in table.constraints if isinstance(c, CheckConstraint)
        }
        assert found == expected, name
        assert expected, name


def test_the_migration_is_frozen_and_uses_batch_mode() -> None:
    for revision in REVISIONS:
        migration = (MIGRATIONS / "versions" / f"{revision}.py").read_text(encoding="utf-8")
        # A migration that imported the application would change when the application does.
        assert not re.search(r"^\s*(?:from|import)\s+ultra_instinct", migration, re.MULTILINE)
    assert "render_as_batch=True" in (MIGRATIONS / "env.py").read_text(encoding="utf-8")
    found = sorted(p.name for p in (MIGRATIONS / "versions").glob("*.py"))
    assert found == [f"{revision}.py" for revision in REVISIONS]


def test_every_connection_has_the_required_settings(engine: Engine) -> None:
    for _ in range(2):  # a second connection is configured like the first
        with engine.connect() as connection:
            assert database.settings(connection) == {
                "foreign_keys": 1,
                "busy_timeout": database.BUSY_TIMEOUT_MS,
                "journal_mode": "wal",
            }
        engine.dispose()


def test_foreign_keys_are_enforced(engine: Engine) -> None:
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO stage_results (run_id, attempt, stage, status, started_at, "
                "ended_at, duration_ms, counts) VALUES (999, 1, 'collect', 'succeeded', "
                "'2026-12-14T11:30:00.000000+00:00', '2026-12-14T11:30:01.000000+00:00', "
                "1000, '{}')"
            )
        )


def first_statement(connection: Connection) -> str:
    """The first thing sent to SQLite on a connection that has not begun a transaction."""
    statements: list[str] = []
    raw = connection.connection.driver_connection
    assert raw is not None
    raw.set_trace_callback(statements.append)
    connection.execute(text("SELECT 1"))
    raw.set_trace_callback(None)
    return statements[0]


def test_a_write_transaction_takes_its_lock_at_the_start(engine: Engine) -> None:
    # Any connection that has not said it only reads is treated as a writer.
    with engine.connect() as connection:
        assert first_statement(connection) == "BEGIN IMMEDIATE"


def test_a_reading_transaction_takes_no_write_lock(engine: Engine) -> None:
    with database.reading(engine) as connection:
        assert first_statement(connection) == "BEGIN"
    # The mark belongs to that connection only: the next one from the pool is a writer.
    with engine.connect() as connection:
        assert first_statement(connection) == "BEGIN IMMEDIATE"


def test_there_is_one_writer_at_a_time(database_file: Path) -> None:
    first = database.create_database_engine(database_file, busy_timeout_ms=50)
    second = database.create_database_engine(database_file, busy_timeout_ms=50)
    try:
        database.upgrade(first)
        with first.begin() as writer:
            writer.execute(
                text(
                    "INSERT INTO runs (cadence, local_date, timezone, attempt, started_at, "
                    "status, application_version, configuration_hash) VALUES ('daily', "
                    "'2026-12-14', 'UTC', 1, '2026-12-14T11:30:00.000000+00:00', 'running', "
                    "'0.0.0', :hash)"
                ),
                {"hash": "a" * 64},
            )
            # The second writer waits for the busy timeout and is then refused.
            with pytest.raises(OperationalError, match="locked"), second.begin():
                pass
            # A connection not marked as reading is treated as a writer, to be safe.
            with pytest.raises(OperationalError, match="locked"), second.connect() as unmarked:
                unmarked.execute(text("SELECT 1"))
            # A reader is not held up by the writer, which is what WAL is for, and sees
            # the last committed state: the uncommitted run is not there.
            with database.reading(second) as reader:
                assert reader.execute(text("SELECT count(*) FROM runs")).scalar_one() == 0
            assert database.current_revision(second) == HEAD
            assert ledger.read_run(second, cadence=Cadence.DAILY, local_date=DAY) is None
        record = ledger.read_run(second, cadence=Cadence.DAILY, local_date=DAY)
        assert record is not None
        with second.begin() as connection:
            connection.execute(text("SELECT 1"))
    finally:
        first.dispose()
        second.dispose()


def test_the_database_is_one_file_beside_its_write_ahead_log(
    engine: Engine, database_file: Path
) -> None:
    with engine.begin() as connection:
        connection.execute(text("SELECT 1"))
    names = {path.name for path in database_file.parent.iterdir()}
    assert database_file.name in names
    assert names <= {database_file.name, f"{database_file.name}-wal", f"{database_file.name}-shm"}


def test_the_path_comes_from_the_argument_then_the_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv(database.DATABASE_ENV, raising=False)
    assert database.database_path() == database.DEFAULT_DATABASE
    monkeypatch.setenv(database.DATABASE_ENV, str(tmp_path / "from-env.sqlite3"))
    assert database.database_path() == tmp_path / "from-env.sqlite3"
    assert database.database_path(tmp_path / "explicit.sqlite3") == tmp_path / "explicit.sqlite3"


def test_a_missing_migrations_directory_is_reported(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(database.MIGRATIONS_ENV, str(tmp_path / "nowhere"))
    with pytest.raises(database.StorageError, match=database.MIGRATIONS_ENV):
        database.migrations_directory()


def test_the_migrations_can_be_found_through_the_environment(
    monkeypatch: pytest.MonkeyPatch, empty_engine: Engine
) -> None:
    monkeypatch.setenv(database.MIGRATIONS_ENV, str(MIGRATIONS))
    database.upgrade(empty_engine)
    assert database.current_revision(empty_engine) == HEAD
