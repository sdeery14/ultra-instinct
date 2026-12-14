"""``ultra-instinct doctor``: is this host in a state to run? (ADR-001 decisions 1 and 8.)
Ported from AI Briefing's ``runtime/doctor.py``.

Each check reports ``ok``, ``warn`` or ``fail`` with one line of detail. A failure means a
run would not work or its briefing could not be delivered. A warning means the run would
work with something missing: a source that is not there yet, for example.

Nothing here changes anything. It creates no directory and no database, makes no model
call, and prints no credential and no source or model text. The database is opened
read-only, so its content and its journal mode stay as they were; SQLite may leave its
own ``-wal`` and ``-shm`` working files beside a database that uses them. It makes two read-only requests
to ProjectBudget, the same two a run makes, when ProjectBudget is configured.

A detail names settings, directories, dates and amounts. It never holds the value of an
environment variable that carries a credential, and never the ProjectBudget address,
which could have one written into it.
"""

import os
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx
from sqlalchemy import Engine, create_engine, select

from ultra_instinct.briefing import export
from ultra_instinct.model.budget import current_spend
from ultra_instinct.settings import CONFIG_ENV, Settings, SettingsError, load_settings
from ultra_instinct.sources import ai_briefing, calendar_snapshot, projectbudget
from ultra_instinct.storage import database, ledger, schema
from ultra_instinct.storage.schema import BriefingStatus, RunStatus

OK, WARN, FAIL = "ok", "warn", "fail"

Access = Callable[[Path, int], bool]


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    detail: str


def _can(path: Path, mode: int, access: Access | None) -> bool:
    return access(path, mode) if access else os.access(path, mode)


# --- configuration ----------------------------------------------------------------------------


def check_configuration(environ: Mapping[str, str]) -> tuple[Check, Settings | None]:
    """Whether ``settings.yaml`` can be read and is consistent."""
    override = environ.get(CONFIG_ENV)
    try:
        settings = load_settings(Path(override) / "settings.yaml" if override else None)
    except SettingsError as error:
        # The loader's messages name a key and never quote the file.
        return Check("configuration", FAIL, str(error)), None
    switch = "on" if settings.real_data.screen_and_synthesise else "off"
    detail = f"{settings.schema_}; model {settings.synthesis.model}; real data is {switch}"
    return Check("configuration", OK, detail), settings


def check_timezone(settings: Settings, now: datetime) -> Check:
    """The time zone a run's day is counted in, and the day it is there now."""
    today = ledger.local_date(now, settings.timezone)
    return Check("time zone", OK, f"{settings.timezone}; today is {today.isoformat()}")


def check_api_key(settings: Settings, environ: Mapping[str, str]) -> Check:
    """Whether the provider's key can be found. Its value is never read into the result."""
    variable = settings.provider.api_key_env
    present = bool(environ.get(variable))
    if not settings.real_data.screen_and_synthesise:
        state = "is set" if present else "is not set"
        return Check("api key", OK, f"{variable} {state}; not needed while real data is off")
    if not present:
        return Check("api key", FAIL, f"{variable} is not set")
    return Check("api key", OK, f"{variable} is set")


# --- the database -----------------------------------------------------------------------------


def _creatable(directory: Path, access: Access | None) -> bool:
    above = next((parent for parent in directory.parents if parent.exists()), None)
    return above is not None and above.is_dir() and _can(above, os.W_OK | os.X_OK, access)


def check_data_directory(database_file: Path, access: Access | None = None) -> Check:
    """The directory holding the database: a run writes the database and its journal there."""
    folder = database_file.parent
    name = "data directory"
    if folder.exists():
        if not folder.is_dir():
            return Check(name, FAIL, f"{folder} is not a directory")
        if not _can(folder, os.W_OK | os.X_OK, access):
            return Check(name, FAIL, f"{folder} cannot be written")
        return Check(name, OK, f"{folder} can be written")
    if not _creatable(folder, access):
        return Check(name, FAIL, f"{folder} does not exist and cannot be created")
    return Check(name, OK, f"{folder} will be created by the first run")


def _read_only(path: Path) -> Engine:
    """An engine that cannot change the database. The application's own engine sets the
    journal mode on every connection, which would rewrite a restored snapshot."""
    address = f"{path.resolve().as_uri()}?mode=ro"
    return create_engine("sqlite://", creator=lambda: sqlite3.connect(address, uri=True))


def check_database(path: Path, access: Access | None = None) -> tuple[Check, bool]:
    """Whether the database can be written and is at the current schema. The second value
    says whether it can be read for the checks that follow."""
    if not path.exists():
        return Check("database", OK, f"{path.name} will be created by the first run"), False
    if not path.is_file():
        return Check("database", FAIL, f"{path.name} is not a file"), False
    if not _can(path, os.W_OK, access):
        # A restored file can belong to another user. A run could read it and not write.
        return Check("database", FAIL, f"{path.name} cannot be written"), False
    engine = _read_only(path)
    try:
        current, head = database.current_revision(engine), database.head_revision()
    except Exception as error:
        return Check("database", FAIL, f"cannot be read: {type(error).__name__}"), False
    finally:
        engine.dispose()
    if current == head:
        return Check("database", OK, f"{path.name} at {head}"), True
    if current is None or current < (head or ""):
        # Revisions are numbered, so an older one sorts first. A run migrates it.
        detail = f"at {current or 'no revision'}, behind {head}; the next run migrates it"
        return Check("database", WARN, detail), False
    detail = f"at {current}, which this version does not know; it expects {head}"
    return Check("database", FAIL, detail), False


def check_last_run(path: Path, now: datetime, timezone: str) -> Check:
    """The latest run, and whether it produced a briefing."""
    runs = schema.runs
    engine = _read_only(path)
    try:
        with database.reading(engine) as connection:
            latest = connection.execute(
                select(runs).order_by(runs.c.started_at.desc(), runs.c.id.desc()).limit(1)
            ).one_or_none()
    finally:
        engine.dispose()
    if latest is None:
        return Check("last run", OK, "no run yet")
    day = latest.local_date.isoformat()
    for_today = "today" if latest.local_date == ledger.local_date(now, timezone) else "not today"
    about = f"{latest.cadence} for {day} ({for_today}), attempt {latest.attempt}"
    if latest.status == RunStatus.FAILED.value:
        # Only the kind of error is on record.
        return Check("last run", FAIL, f"failed: {about} ({latest.error_class or 'unknown'})")
    if latest.status == RunStatus.RUNNING.value:
        return Check("last run", WARN, f"still running, or its process died: {about}")
    status = WARN if latest.briefing_status == BriefingStatus.DEGRADED.value else OK
    return Check("last run", status, f"{latest.briefing_status}: {about}")


def check_spend(path: Path, settings: Settings, now: datetime) -> Check:
    """This month's model spend against the limit."""
    engine = _read_only(path)
    try:
        spend = current_spend(engine, settings.budget.monthly_limit, now)
    finally:
        engine.dispose()
    currency = settings.budget.currency
    detail = (
        f"{spend.month_to_date:.4f} of {spend.monthly_limit:.2f} {currency} this month; "
        f"{spend.today:.4f} of {spend.daily_allowance:.4f} today"
    )
    if spend.left_this_month <= 0:
        return Check("spend", FAIL, detail + "; the monthly limit is reached")
    if spend.left_today <= 0:
        return Check("spend", WARN, detail + "; today's allowance is used")
    return Check("spend", OK, detail)


# --- where the briefing goes ------------------------------------------------------------------


def check_export_directory(environ: Mapping[str, str], access: Access | None = None) -> Check:
    """Where the briefing is written. The first export creates it, so a directory that
    does not exist yet is fine if it can be made."""
    name = "export directory"
    configured = environ.get(export.EXPORT_ENV)
    if not configured:
        return Check(name, FAIL, f"{export.EXPORT_ENV} is not set")
    directory = Path(configured)
    if directory.exists():
        if not directory.is_dir():
            return Check(name, FAIL, f"{directory} is not a directory")
        if not _can(directory, os.W_OK | os.X_OK, access):
            return Check(name, FAIL, f"{directory} cannot be written")
        return Check(name, OK, f"{directory} can be written")
    if not _creatable(directory, access):
        return Check(name, FAIL, f"{directory} does not exist and cannot be created")
    return Check(name, OK, f"{directory} will be created by the first export")


# --- the sources ------------------------------------------------------------------------------

# A file that is not there yet, or is yesterday's, is normal before the source's own
# morning job has run. Every other reason means the file itself is wrong.
_NOT_YET = frozenset({"missing", "stale"})


def _read_directory(
    name: str, variable: str, environ: Mapping[str, str], access: Access | None
) -> Path | Check:
    """A source's directory, or the check that says why it cannot be used."""
    configured = environ.get(variable)
    if not configured:
        detail = f"{variable} is not set; the section will say the source is unavailable"
        return Check(name, WARN, detail)
    directory = Path(configured)
    if not directory.is_dir():
        return Check(name, FAIL, f"{directory} does not exist")
    if not _can(directory, os.R_OK | os.X_OK, access):
        return Check(name, FAIL, f"{directory} cannot be read")
    return directory


def check_ai_briefing(
    environ: Mapping[str, str], now: datetime, access: Access | None = None
) -> Check:
    """AI Briefing's export: the directory, and what a run would do with today's file."""
    name = "ai briefing"
    directory = _read_directory(name, ai_briefing.EXPORT_ENV, environ, access)
    if isinstance(directory, Check):
        return directory
    verdict = ai_briefing.accept(ai_briefing.read_export(directory), now)
    if verdict.reason in (ai_briefing.ACCEPTED, ai_briefing.EMPTY):
        return Check(name, OK, f"{verdict.reason}: {verdict.detail}")
    status = WARN if verdict.reason in _NOT_YET else FAIL
    return Check(name, status, f"{verdict.reason}: {verdict.detail}")


def check_calendar(
    environ: Mapping[str, str], now: datetime, access: Access | None = None
) -> Check:
    """The calendar snapshot: the directory, and whether today's snapshot is there."""
    name = "calendar"
    directory = _read_directory(name, calendar_snapshot.SNAPSHOT_ENV, environ, access)
    if isinstance(directory, Check):
        return directory
    result = calendar_snapshot.collect(directory, now)
    if result.available:
        return Check(name, OK, f"current; {len(result.items)} event(s) in the next days")
    reason = result.reason_code or "unavailable"
    return Check(name, WARN if reason in _NOT_YET else FAIL, f"{reason}: no usable snapshot")


# ProjectBudget not answering is a warning: it runs elsewhere and may simply be off. A
# setting that is wrong, a token it refuses, or an answer in another shape needs fixing.
_PROJECTBUDGET_WARNINGS = frozenset(
    {projectbudget.UNREACHABLE, projectbudget.TIMEOUT, projectbudget.ERROR_STATUS}
)


def check_projectbudget(
    environ: Mapping[str, str], transport: httpx.BaseTransport | None = None
) -> Check:
    """Whether ProjectBudget answers. Neither its address nor its token is printed."""
    name = "projectbudget"
    url = environ.get(projectbudget.URL_ENV) or None
    token = environ.get(projectbudget.TOKEN_ENV) or None
    if not url and not token:
        detail = (
            f"{projectbudget.URL_ENV} is not set; the section will say the source is unavailable"
        )
        return Check(name, WARN, detail)
    result = projectbudget.collect(url, token, transport=transport)
    if result.available:
        return Check(name, OK, f"answered; {len(result.items)} item(s) to buy")
    reason = result.reason_code or "unavailable"
    status = WARN if reason in _PROJECTBUDGET_WARNINGS else FAIL
    return Check(name, status, f"{reason}: {result.reason}")


# --- all of them ------------------------------------------------------------------------------


def run_checks(
    environ: Mapping[str, str] | None = None,
    *,
    now: datetime | None = None,
    transport: httpx.BaseTransport | None = None,
    access: Access | None = None,
) -> list[Check]:
    """Every check, in the order a run meets what it checks."""
    environ = os.environ if environ is None else environ
    now = now or datetime.now(UTC)
    configuration, settings = check_configuration(environ)
    checks = [configuration]
    if settings is not None:
        checks += [check_timezone(settings, now), check_api_key(settings, environ)]
    path = database.database_path(environ.get(database.DATABASE_ENV))
    checks.append(check_data_directory(path, access))
    database_check, readable = check_database(path, access)
    checks.append(database_check)
    checks.append(check_export_directory(environ, access))
    checks += [
        check_ai_briefing(environ, now, access),
        check_calendar(environ, now, access),
        check_projectbudget(environ, transport),
    ]
    if readable and settings is not None:
        checks += [check_last_run(path, now, settings.timezone), check_spend(path, settings, now)]
    return checks


def worst(checks: Sequence[Check]) -> str:
    statuses = {check.status for check in checks}
    return FAIL if FAIL in statuses else WARN if WARN in statuses else OK


def render(checks: Sequence[Check]) -> str:
    """One line per check."""
    width = max(len(check.name) for check in checks)
    lines = [f"{check.status:<4}  {check.name.ljust(width)}  {check.detail}" for check in checks]
    return "\n".join(lines) + "\n"
