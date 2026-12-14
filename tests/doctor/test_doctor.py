"""``ultra-instinct doctor`` on a prepared directory tree (ADR-001 decisions 1 and 8).

Every input is synthetic. ProjectBudget is a transport that answers from the synthetic
fixtures, or fails as told. Nothing reaches a network, and no model is called.
"""

import json
import os
import sqlite3
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import insert

from ultra_instinct import cli, doctor
from ultra_instinct.briefing import export
from ultra_instinct.doctor import FAIL, OK, WARN, Check
from ultra_instinct.settings import CONFIG_ENV, load_settings
from ultra_instinct.sources import ai_briefing, calendar_snapshot, projectbudget
from ultra_instinct.storage import database, ledger, schema
from ultra_instinct.storage.schema import BriefingStatus, Cadence

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "tests" / "contracts"
PROJECTBUDGET = ROOT / "tests" / "sources" / "projectbudget_v1"
SETTINGS = load_settings(ROOT / "config" / "settings.yaml")
NOW = datetime(2026, 12, 14, 11, 30, tzinfo=UTC)
TODAY = date(2026, 12, 14)
BASE = "http://projectbudget.test:8000"
# Made-up values the tests look for wherever they must not appear.
TOKEN = "example-token-for-tests-only"  # noqa: S105
KEY = "fakefakefake-key"
IN_ADDRESS = "fakefakefake-address"

Handler = Callable[[httpx.Request], httpx.Response]


def read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def answers(request: httpx.Request) -> httpx.Response:
    name = "backlog" if request.url.path == projectbudget.BACKLOG_PATH else "forecast"
    return httpx.Response(200, json=read(PROJECTBUDGET / f"{name}.json"))


def refuses(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("connection refused", request=request)


def slow(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("timed out", request=request)


def status(code: int) -> Handler:
    return lambda request: httpx.Response(code, json={"detail": "no"})


class Host:
    """A prepared tree: every directory in place and every source current."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.data = root / "data"
        self.export = root / "export"
        self.ai = root / "ai-briefing"
        self.calendar = root / "calendar"
        for directory in (self.data, self.export, self.ai, self.calendar):
            directory.mkdir()
        self.database = self.data / "ultra_instinct.sqlite3"
        briefing = read(CONTRACTS / "daily_briefing_v1" / "valid" / "ready_typical.json")
        briefing |= {"local_date": TODAY.isoformat(), "generated_at": "2026-12-14T11:15:00Z"}
        self.write(self.ai / ai_briefing.EXPORT_FILE, briefing)
        self.snapshot = read(CONTRACTS / "calendar_snapshot_v1" / "valid" / "typical.json")
        self.write(self.calendar / calendar_snapshot.SNAPSHOT_FILE, self.snapshot)
        self.environ = {
            database.DATABASE_ENV: str(self.database),
            export.EXPORT_ENV: str(self.export),
            ai_briefing.EXPORT_ENV: str(self.ai),
            calendar_snapshot.SNAPSHOT_ENV: str(self.calendar),
            projectbudget.URL_ENV: BASE,
            projectbudget.TOKEN_ENV: TOKEN,
            "ANTHROPIC_API_KEY": KEY,
        }
        self.handler: Handler = answers

    @staticmethod
    def write(path: Path, document: Any) -> None:
        path.write_text(json.dumps(document), encoding="utf-8")

    def migrate(self, revision: str = "head") -> None:
        engine = database.create_database_engine(self.database)
        try:
            database.upgrade(engine, revision)
        finally:
            engine.dispose()

    def checks(self, **more: Any) -> dict[str, Check]:
        found = doctor.run_checks(
            self.environ, now=NOW, transport=httpx.MockTransport(self.handler), **more
        )
        assert len({check.name for check in found}) == len(found)
        return {check.name: check for check in found}

    def status_of(self, name: str, **more: Any) -> tuple[str, str]:
        check = self.checks(**more)[name]
        return check.status, check.detail


@pytest.fixture
def host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Host:
    for name in (CONFIG_ENV, "ULTRA_INSTINCT_SCHEMAS", "ULTRA_INSTINCT_MIGRATIONS"):
        monkeypatch.delenv(name, raising=False)
    return Host(tmp_path)


def a_run(host: Host, *, close: str = "completed", briefing: BriefingStatus | None = None) -> None:
    engine = database.create_database_engine(host.database)
    try:
        start = ledger.start_run(
            engine,
            cadence=Cadence.DAILY,
            local_date=TODAY,
            timezone=SETTINGS.timezone,
            application_version="0.0.0-test",
            configuration_hash="0" * 64,
            clock=lambda: NOW,
        )
        if close == "completed":
            ledger.complete_run(
                engine,
                run_id=start.run_id,
                briefing_status=briefing or BriefingStatus.READY,
                clock=lambda: NOW,
            )
        elif close == "failed":
            ledger.fail_run(
                engine,
                run_id=start.run_id,
                error=RuntimeError("Marker-Error-Message-44dd"),
                clock=lambda: NOW,
            )
    finally:
        engine.dispose()


def a_call(host: Host, cost: str) -> None:
    engine = database.create_database_engine(host.database)
    try:
        with engine.begin() as connection:
            connection.execute(
                insert(schema.model_calls).values(
                    run_id=1,
                    attempt=1,
                    purpose="synthesis",
                    prompt_version="synthesis.v1",
                    provider="anthropic",
                    model=SETTINGS.synthesis.model,
                    effort="medium",
                    max_output_tokens=4000,
                    request_hash="0" * 64,
                    tokens_in=1,
                    tokens_out=1,
                    cost_usd=Decimal(cost),
                    worst_case_usd=Decimal(cost),
                    prices_verified_on=date(2026, 11, 21),
                    status="succeeded",
                    created_at=NOW,
                )
            )
    finally:
        engine.dispose()


# --- everything in place ----------------------------------------------------------------------


def test_a_prepared_host_passes_every_check(host: Host) -> None:
    host.migrate()
    a_run(host)
    checks = host.checks()
    assert list(checks) == [
        "configuration",
        "time zone",
        "api key",
        "data directory",
        "database",
        "export directory",
        "ai briefing",
        "calendar",
        "projectbudget",
        "last run",
        "spend",
    ]
    assert {name: check.status for name, check in checks.items()} == dict.fromkeys(checks, OK)
    assert checks["time zone"].detail == "America/New_York; today is 2026-12-14"
    assert checks["configuration"].detail.endswith("real data is off")
    assert checks["last run"].detail == "ready: daily for 2026-12-14 (today), attempt 1"
    assert checks["spend"].detail.startswith("0.0000 of 15.00 USD this month")
    assert doctor.worst(list(checks.values())) == OK


def test_a_new_host_with_no_database_and_no_sources_warns_and_does_not_fail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(CONFIG_ENV, raising=False)
    environ = {
        database.DATABASE_ENV: str(tmp_path / "data" / "ultra_instinct.sqlite3"),
        export.EXPORT_ENV: str(tmp_path / "export"),
    }
    checks = {check.name: check for check in doctor.run_checks(environ, now=NOW)}
    assert {name: check.status for name, check in checks.items()} == {
        "configuration": OK,
        "time zone": OK,
        "api key": OK,
        "data directory": OK,
        "database": OK,
        "export directory": OK,
        "ai briefing": WARN,
        "calendar": WARN,
        "projectbudget": WARN,
    }
    assert checks["data directory"].detail.endswith("will be created by the first run")
    assert checks["database"].detail.endswith("will be created by the first run")
    assert checks["export directory"].detail.endswith("will be created by the first export")
    assert doctor.worst(list(checks.values())) == WARN
    # It looked and changed nothing.
    assert list(tmp_path.iterdir()) == []


# --- configuration ----------------------------------------------------------------------------


def test_settings_that_cannot_be_read_fail_and_the_checks_that_need_them_are_left_out(
    host: Host,
) -> None:
    host.migrate()
    host.environ[CONFIG_ENV] = str(host.root / "nowhere")
    checks = host.checks()
    assert checks["configuration"].status == FAIL
    assert "cannot read the settings" in checks["configuration"].detail
    for name in ("time zone", "api key", "last run", "spend"):
        assert name not in checks
    assert checks["database"].status == OK  # the rest still run


def test_settings_that_are_not_valid_fail_without_quoting_the_file(host: Host) -> None:
    config = host.root / "config"
    config.mkdir()
    text = (ROOT / "config" / "settings.yaml").read_text(encoding="utf-8")
    (config / "settings.yaml").write_text(
        text.replace("timezone: America/New_York", "timezone: Marker/Not-A-Zone"), encoding="utf-8"
    )
    host.environ[CONFIG_ENV] = str(config)
    status, detail = host.status_of("configuration")
    assert status == FAIL
    assert "timezone" in detail
    assert "Marker" not in detail


def test_the_api_key_is_needed_only_when_real_data_is_on(host: Host) -> None:
    assert host.status_of("api key") == (
        OK,
        "ANTHROPIC_API_KEY is set; not needed while real data is off",
    )
    del host.environ["ANTHROPIC_API_KEY"]
    assert host.status_of("api key") == (
        OK,
        "ANTHROPIC_API_KEY is not set; not needed while real data is off",
    )
    on = SETTINGS.model_copy(
        update={"real_data": SETTINGS.real_data.model_copy(update={"screen_and_synthesise": True})}
    )
    assert doctor.check_api_key(on, {}) == Check("api key", FAIL, "ANTHROPIC_API_KEY is not set")
    assert doctor.check_api_key(on, {"ANTHROPIC_API_KEY": KEY}) == Check(
        "api key", OK, "ANTHROPIC_API_KEY is set"
    )


# --- the database -----------------------------------------------------------------------------


def test_a_database_behind_the_current_schema_is_a_warning(host: Host) -> None:
    host.migrate("0001_runs_and_stage_results")
    checks = host.checks()
    assert checks["database"].status == WARN
    assert "the next run migrates it" in checks["database"].detail
    # It is not read with tables missing.
    assert "last run" not in checks
    assert "spend" not in checks


def test_a_database_from_a_newer_version_is_a_failure(host: Host) -> None:
    host.migrate()
    engine = database.create_database_engine(host.database)
    with engine.begin() as connection:
        connection.exec_driver_sql("UPDATE alembic_version SET version_num = '9999_later'")
    engine.dispose()
    status, detail = host.status_of("database")
    assert status == FAIL
    assert "which this version does not know" in detail


def test_a_database_that_is_not_one_is_a_failure(host: Host) -> None:
    host.database.write_text("Marker-Not-A-Database " * 200, encoding="utf-8")
    status, detail = host.status_of("database")
    assert status == FAIL
    assert detail.startswith("cannot be read: ")
    assert "Marker" not in detail
    host.database.unlink()
    host.database.mkdir()
    assert host.status_of("database") == (FAIL, "ultra_instinct.sqlite3 is not a file")


def test_a_database_that_cannot_be_written_is_a_failure(host: Host) -> None:
    # As after restoring a snapshot that belongs to another user: readable, not writable.
    host.migrate()
    a_run(host)

    def read_only(path: Path, mode: int) -> bool:
        return not (path == host.database and mode & os.W_OK)

    checks = host.checks(access=read_only)
    assert (checks["database"].status, checks["database"].detail) == (
        FAIL,
        "ultra_instinct.sqlite3 cannot be written",
    )
    assert checks["data directory"].status == OK
    assert "last run" not in checks


def test_a_restored_snapshot_is_checked_without_being_changed(host: Host) -> None:
    # A snapshot is kept in DELETE journal mode. Checking it must not switch it to WAL.
    host.migrate()
    a_run(host, briefing=BriefingStatus.DEGRADED)
    a_call(host, "0.25")
    connection = sqlite3.connect(host.database)
    assert connection.execute("PRAGMA journal_mode = DELETE").fetchone() == ("delete",)
    connection.close()
    before = host.database.read_bytes()
    assert sorted(path.name for path in host.data.iterdir()) == [host.database.name]

    checks = host.checks()
    assert checks["database"].status == OK
    assert checks["last run"].detail.startswith("degraded: daily for 2026-12-14")
    assert checks["spend"].detail.startswith("0.2500 of 15.00 USD")

    assert host.database.read_bytes() == before
    assert sorted(path.name for path in host.data.iterdir()) == [host.database.name]
    connection = sqlite3.connect(host.database)
    assert connection.execute("PRAGMA journal_mode").fetchone() == ("delete",)
    connection.close()


def test_a_database_in_use_is_checked_without_its_content_changing(host: Host) -> None:
    host.migrate()
    a_run(host)
    before = host.database.read_bytes()
    checks = host.checks()
    assert (checks["database"].status, checks["last run"].status) == (OK, OK)
    assert host.database.read_bytes() == before


def test_the_data_directory_must_be_one_that_can_be_written(host: Host) -> None:
    def read_only(path: Path, mode: int) -> bool:
        return not (path == host.data and mode & os.W_OK)

    assert host.status_of("data directory", access=read_only) == (
        FAIL,
        f"{host.data} cannot be written",
    )
    host.environ[database.DATABASE_ENV] = str(host.export / "latest.json" / "db.sqlite3")
    (host.export / "latest.json").write_text("{}", encoding="utf-8")
    assert host.status_of("data directory")[0] == FAIL
    host.environ[database.DATABASE_ENV] = str(host.root / "new" / "db.sqlite3")
    assert host.status_of("data directory", access=lambda path, mode: False) == (
        FAIL,
        f"{host.root / 'new'} does not exist and cannot be created",
    )


# --- the last run and the spend ---------------------------------------------------------------


def test_the_last_run_is_ok_degraded_failed_or_still_running(host: Host) -> None:
    host.migrate()
    assert host.status_of("last run") == (OK, "no run yet")
    a_run(host, close="failed")
    status, detail = host.status_of("last run")
    assert (status, detail) == (
        FAIL,
        "failed: daily for 2026-12-14 (today), attempt 1 (RuntimeError)",
    )
    assert "Marker-Error-Message" not in detail
    a_run(host, close="never")  # the same day again, and its process dies
    assert host.status_of("last run") == (
        WARN,
        "still running, or its process died: daily for 2026-12-14 (today), attempt 2",
    )


def test_a_degraded_briefing_is_a_warning_and_an_old_run_is_named_as_old(host: Host) -> None:
    host.migrate()
    a_run(host, briefing=BriefingStatus.DEGRADED)
    assert host.status_of("last run") == (
        WARN,
        "degraded: daily for 2026-12-14 (today), attempt 1",
    )
    later = doctor.check_last_run(host.database, datetime(2026, 12, 16, 12, tzinfo=UTC), "UTC")
    assert later.detail == "degraded: daily for 2026-12-14 (not today), attempt 1"


def test_the_spend_warns_at_the_days_allowance_and_fails_at_the_monthly_limit(host: Host) -> None:
    host.migrate()
    a_run(host)
    a_call(host, "0.25")
    status, detail = host.status_of("spend")
    assert (status, detail) == (OK, "0.2500 of 15.00 USD this month; 0.2500 of 0.8333 today")
    a_call(host, "0.75")
    status, detail = host.status_of("spend")
    assert status == WARN
    assert detail.endswith("today's allowance is used")
    a_call(host, "14.00")
    status, detail = host.status_of("spend")
    assert status == FAIL
    assert detail.endswith("the monthly limit is reached")


# --- where the briefing goes ------------------------------------------------------------------


def test_the_export_directory_must_be_set_and_writable(host: Host) -> None:
    assert host.status_of("export directory") == (OK, f"{host.export} can be written")

    def read_only(path: Path, mode: int) -> bool:
        return not (path == host.export and mode & os.W_OK)

    assert host.status_of("export directory", access=read_only) == (
        FAIL,
        f"{host.export} cannot be written",
    )
    del host.environ[export.EXPORT_ENV]
    assert host.status_of("export directory") == (FAIL, "ULTRA_INSTINCT_EXPORT is not set")
    host.environ[export.EXPORT_ENV] = str(host.ai / ai_briefing.EXPORT_FILE)
    assert host.status_of("export directory")[0] == FAIL  # a file, not a directory


# --- the sources ------------------------------------------------------------------------------


def test_ai_briefing_is_ok_when_todays_file_is_there(host: Host) -> None:
    assert host.status_of("ai briefing") == (OK, "accepted: ready briefing for 2026-12-14")


def test_ai_briefing_missing_or_from_yesterday_is_a_warning(host: Host) -> None:
    path = host.ai / ai_briefing.EXPORT_FILE
    document = read(path)
    host.write(path, document | {"local_date": "2026-12-13"})
    status, detail = host.status_of("ai briefing")
    assert (status, detail.split(":")[0]) == (WARN, "stale")
    path.unlink()
    assert host.status_of("ai briefing") == (WARN, "missing: there is no export file")


def test_an_ai_briefing_file_that_is_wrong_is_a_failure_and_is_not_quoted(host: Host) -> None:
    path = host.ai / ai_briefing.EXPORT_FILE
    host.write(path, read(path) | {"status": "Marker-Not-A-Status"})
    status, detail = host.status_of("ai briefing")
    assert (status, detail.split(":")[0]) == (FAIL, "invalid")
    assert "Marker" not in detail
    path.write_text('{"cut off": ', encoding="utf-8")
    assert host.status_of("ai briefing")[0] == FAIL


def test_a_source_directory_that_is_set_must_exist_and_be_readable(host: Host) -> None:
    def unreadable(path: Path, mode: int) -> bool:
        return not (path in (host.ai, host.calendar) and mode & os.R_OK)

    assert host.status_of("ai briefing", access=unreadable) == (FAIL, f"{host.ai} cannot be read")
    assert host.status_of("calendar", access=unreadable) == (
        FAIL,
        f"{host.calendar} cannot be read",
    )
    host.environ[ai_briefing.EXPORT_ENV] = str(host.root / "gone")
    host.environ[calendar_snapshot.SNAPSHOT_ENV] = str(host.root / "gone-too")
    assert host.status_of("ai briefing") == (FAIL, f"{host.root / 'gone'} does not exist")
    assert host.status_of("calendar") == (FAIL, f"{host.root / 'gone-too'} does not exist")


def test_the_calendar_is_ok_current_warns_when_not_yet_written_and_fails_when_wrong(
    host: Host,
) -> None:
    path = host.calendar / calendar_snapshot.SNAPSHOT_FILE
    assert host.status_of("calendar") == (OK, "current; 2 event(s) in the next days")
    host.write(path, host.snapshot | {"generated_at": "2026-12-10T11:00:00Z"})
    assert host.status_of("calendar") == (WARN, "stale: no usable snapshot")
    path.unlink()
    assert host.status_of("calendar") == (WARN, "missing: no usable snapshot")
    host.write(path, host.snapshot | {"events": "Marker-Not-A-List"})
    status, detail = host.status_of("calendar")
    assert (status, detail) == (FAIL, "invalid: no usable snapshot")


@pytest.mark.parametrize(
    ("handler", "expected", "reason"),
    [
        (answers, OK, "answered"),
        (refuses, WARN, "unreachable"),
        (slow, WARN, "timeout"),
        (status(503), WARN, "error_status"),
        (status(401), FAIL, "unauthorised"),
        (
            lambda request: httpx.Response(200, json={"rows": "Marker-Wrong"}),
            FAIL,
            "unexpected_shape",
        ),
    ],
)
def test_projectbudget_unreachable_is_a_warning_not_a_failure(
    host: Host, handler: Handler, expected: str, reason: str
) -> None:
    host.handler = handler
    status, detail = host.status_of("projectbudget")
    assert status == expected
    assert detail.startswith(reason)
    assert "Marker" not in detail


def test_projectbudget_half_configured_is_a_failure(host: Host) -> None:
    del host.environ[projectbudget.TOKEN_ENV]
    status, detail = host.status_of("projectbudget")
    assert (status, detail.split(":")[0]) == (FAIL, "not_configured")


def test_projectbudget_is_asked_only_what_a_run_asks(host: Host) -> None:
    asked: list[httpx.Request] = []

    def recording(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return answers(request)

    host.handler = recording
    host.checks()
    assert [(request.method, request.url.path) for request in asked] == [
        ("GET", projectbudget.BACKLOG_PATH),
        ("GET", projectbudget.FORECAST_PATH),
    ]


# --- what is printed --------------------------------------------------------------------------


@pytest.mark.parametrize("handler", [answers, refuses, status(401), status(503)])
def test_no_credential_value_is_printed(host: Host, handler: Handler) -> None:
    host.migrate()
    a_run(host, close="failed")
    host.handler = handler
    # The address carries a credential of its own, as an address can.
    host.environ[projectbudget.URL_ENV] = f"http://user:{IN_ADDRESS}@projectbudget.test:8000"
    printed = doctor.render(list(host.checks().values()))
    for secret in (TOKEN, KEY, IN_ADDRESS, "projectbudget.test"):
        assert secret not in printed
    assert "ANTHROPIC_API_KEY is set" in printed  # the name, never the value


def test_no_source_text_is_printed(host: Host) -> None:
    printed = doctor.render(list(host.checks().values()))
    briefing = read(host.ai / ai_briefing.EXPORT_FILE)
    said = [story["headline"] for story in briefing["stories"]]
    said += [event["title"] for event in host.snapshot["events"]]
    said += [row["name"] for row in read(PROJECTBUDGET / "backlog.json")["rows"]]
    assert len(said) > 5
    for text in said:
        assert text not in printed


def test_one_line_is_printed_for_each_check(host: Host) -> None:
    checks = list(host.checks().values())
    lines = doctor.render(checks).splitlines()
    assert len(lines) == len(checks)
    for line, check in zip(lines, checks, strict=True):
        assert line.startswith(f"{check.status:<4}  {check.name}")
        assert line.endswith(check.detail)


def test_the_checks_change_nothing(host: Host) -> None:
    host.migrate()
    a_run(host)

    def tree() -> dict[str, tuple[int, int]]:
        return {
            path.relative_to(host.root).as_posix(): (path.stat().st_size, path.stat().st_mtime_ns)
            for path in sorted(host.root.rglob("*"))
            if path.is_file() and not path.name.endswith(("-wal", "-shm"))
        }

    before = tree()
    host.checks()
    assert tree() == before
    assert list(host.export.iterdir()) == []


# --- the command ------------------------------------------------------------------------------


def use(host: Host, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (ai_briefing.EXPORT_ENV, calendar_snapshot.SNAPSHOT_ENV, export.EXPORT_ENV):
        monkeypatch.setenv(name, host.environ[name])
    monkeypatch.setenv(database.DATABASE_ENV, host.environ[database.DATABASE_ENV])
    # ProjectBudget is left out: the command would reach for the network.
    for name in (projectbudget.URL_ENV, projectbudget.TOKEN_ENV, "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(name, raising=False)


def test_the_command_exits_zero_with_warnings_and_prints_one_line_a_check(
    host: Host, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    use(host, monkeypatch)
    host.migrate()
    assert cli.main(["doctor"]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    lines = captured.out.splitlines()
    assert [line.split()[0] for line in lines].count("warn") >= 1  # ProjectBudget is not set
    assert not any(line.startswith("fail") for line in lines)
    assert any(line.startswith("warn  projectbudget") for line in lines)


def test_the_command_exits_non_zero_when_a_check_fails(
    host: Host, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    use(host, monkeypatch)
    monkeypatch.delenv(export.EXPORT_ENV)
    assert cli.main(["doctor"]) == 1
    out = capsys.readouterr().out
    assert "fail  export directory  ULTRA_INSTINCT_EXPORT is not set" in out
