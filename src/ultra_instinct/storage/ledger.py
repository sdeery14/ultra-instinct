"""The run ledger: one run per cadence and local date (ADR-001 decisions 4, 5 and 9).

A run is opened, each stage is recorded as it ends, and the run is closed. Each of those
is its own transaction, so what happened is on record even if the process dies next.

- **A completed key is not run again.** :func:`start_run` says so and changes nothing.
- **A failed or interrupted run is taken over.** The same row is used with the attempt
  number raised, and the earlier attempt's stage results stay on record. The caller holds
  the run lock, so a run left ``running`` can only be one whose process died. This is how
  AI Briefing's job ledger treats a crashed job.
- **A failed stage does not fail the run.** It is recorded, and later stages run with
  what is available (ADR-001 decision 3). A run fails only when it cannot go on.

**No item text reaches the ledger.** A stage is described by a name from a fixed list,
times, counts, a hash, a short reason code and the class name of an error, never its
message: an error message can quote the text that caused it.

Adapted from AI Briefing's ``storage/jobs.py``.
"""

import hashlib
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, insert, select, update

from ultra_instinct.storage import database, schema
from ultra_instinct.storage.schema import BriefingStatus, Cadence, RunStatus, Stage, StageStatus

Clock = Callable[[], datetime]

_HASH = re.compile(r"[0-9a-f]{64}")
_CODE = re.compile(r"[a-z][a-z0-9_]{0,63}")
_CLASS = re.compile(r"[A-Za-z_][A-Za-z0-9_.]{0,99}")


class LedgerError(RuntimeError):
    """The ledger was asked to record something it does not hold, or out of order."""


def utc_now() -> datetime:
    return datetime.now(UTC)


def local_date(now: datetime, timezone: str) -> date:
    """The calendar date at ``now`` in the configured time zone.

    This is the date a run is for. It is not the UTC date and not the host's: late in
    the evening the UTC date is already tomorrow's.
    """
    if now.tzinfo is None:
        raise ValueError("a time without a time zone has no local date")
    return now.astimezone(ZoneInfo(timezone)).date()


def hash_input(value: Any) -> str:
    """SHA-256 of a JSON-serialisable value, written the same way every time.

    A stage records this instead of what it was given.
    """
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class RunStart:
    run_id: int
    attempt: int
    proceed: bool  # False when the key had already completed and nothing is to be done
    previous_status: RunStatus | None  # what was on record for this key before the call

    @property
    def interrupted(self) -> bool:
        """True when the earlier attempt was still ``running``: its process died."""
        return self.proceed and self.previous_status is RunStatus.RUNNING


@dataclass(frozen=True)
class StageRecord:
    attempt: int
    stage: Stage
    status: StageStatus
    started_at: datetime
    ended_at: datetime
    duration_ms: int
    input_hash: str | None
    counts: Mapping[str, int]
    reason: str | None
    error_class: str | None


@dataclass(frozen=True)
class RunRecord:
    run_id: int
    cadence: Cadence
    local_date: date
    timezone: str
    attempt: int
    started_at: datetime
    ended_at: datetime | None
    status: RunStatus
    briefing_status: BriefingStatus | None
    error_class: str | None
    application_version: str
    configuration_hash: str
    stages: tuple[StageRecord, ...]  # every attempt's, oldest first


def _checked_hash(value: str, what: str) -> str:
    if not _HASH.fullmatch(value):
        raise LedgerError(f"{what} must be a SHA-256 in lower-case hexadecimal")
    return value


def _error_class(error: BaseException | None) -> str | None:
    """The class of an error and never its message."""
    if error is None:
        return None
    name = type(error).__qualname__
    return name if _CLASS.fullmatch(name) else "Exception"


def _checked_counts(counts: Mapping[str, int] | None) -> str:
    checked: dict[str, int] = {}
    for name, count in (counts or {}).items():
        if not isinstance(name, str) or not _CODE.fullmatch(name):
            raise LedgerError("a count's name must be a short lower-case code")
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise LedgerError(f"the count {name} must be a whole number, zero or more")
        checked[name] = count
    return json.dumps(checked, sort_keys=True)


def start_run(
    engine: Engine,
    *,
    cadence: Cadence,
    local_date: date,
    timezone: str,
    application_version: str,
    configuration_hash: str,
    clock: Clock = utc_now,
) -> RunStart:
    """Open the run for this cadence and local date, unless it has already completed.

    The caller holds the run lock, so no other writer runs at the same time.
    """
    runs = schema.runs
    _checked_hash(configuration_hash, "the configuration hash")
    with engine.begin() as connection:
        existing = connection.execute(
            select(runs.c.id, runs.c.status, runs.c.attempt).where(
                runs.c.cadence == cadence.value, runs.c.local_date == local_date
            )
        ).one_or_none()
        if existing is None:
            run_id: int = connection.execute(
                insert(runs)
                .values(
                    cadence=cadence.value,
                    local_date=local_date,
                    timezone=timezone,
                    attempt=1,
                    started_at=clock(),
                    status=RunStatus.RUNNING.value,
                    application_version=application_version,
                    configuration_hash=configuration_hash,
                )
                .returning(runs.c.id)
            ).scalar_one()
            return RunStart(run_id, attempt=1, proceed=True, previous_status=None)
        previous = RunStatus(existing.status)
        if previous is RunStatus.COMPLETED:
            return RunStart(existing.id, existing.attempt, proceed=False, previous_status=previous)
        # An earlier attempt failed or its process died. The same row is used.
        attempt: int = existing.attempt + 1
        connection.execute(
            update(runs)
            .where(runs.c.id == existing.id)
            .values(
                timezone=timezone,
                attempt=attempt,
                started_at=clock(),
                ended_at=None,
                status=RunStatus.RUNNING.value,
                briefing_status=None,
                error_class=None,
                application_version=application_version,
                configuration_hash=configuration_hash,
            )
        )
        return RunStart(existing.id, attempt, proceed=True, previous_status=previous)


def record_stage(
    engine: Engine,
    *,
    run_id: int,
    stage: Stage,
    status: StageStatus,
    started_at: datetime,
    ended_at: datetime,
    input_hash: str | None = None,
    counts: Mapping[str, int] | None = None,
    reason: str | None = None,
    error: BaseException | None = None,
) -> None:
    """Record how one stage of the current attempt ended. Each stage is recorded once."""
    if started_at.tzinfo is None or ended_at.tzinfo is None:
        raise LedgerError("a stage's times need a time zone")
    # Two times in the same zone are compared and subtracted by their wall clocks, which
    # is wrong across a clock change. In UTC they are instants.
    started_at, ended_at = started_at.astimezone(UTC), ended_at.astimezone(UTC)
    if ended_at < started_at:
        raise LedgerError("a stage cannot end before it starts")
    if input_hash is not None:
        _checked_hash(input_hash, "the input hash")
    if reason is not None and not _CODE.fullmatch(reason):
        raise LedgerError("a reason must be a short lower-case code, not a sentence")
    if status is StageStatus.SKIPPED and reason is None:
        raise LedgerError("a skipped stage needs a reason")
    duration_ms = round((ended_at - started_at).total_seconds() * 1000)
    results = schema.stage_results
    with engine.begin() as connection:
        run = connection.execute(
            select(schema.runs.c.status, schema.runs.c.attempt).where(schema.runs.c.id == run_id)
        ).one_or_none()
        if run is None:
            raise LedgerError(f"there is no run {run_id}")
        if run.status != RunStatus.RUNNING.value:
            raise LedgerError(f"run {run_id} is {run.status}; a stage is recorded while it runs")
        already = connection.execute(
            select(results.c.id).where(
                results.c.run_id == run_id,
                results.c.attempt == run.attempt,
                results.c.stage == stage.value,
            )
        ).one_or_none()
        if already is not None:
            raise LedgerError(f"the {stage.value} stage of run {run_id} is already recorded")
        connection.execute(
            insert(results).values(
                run_id=run_id,
                attempt=run.attempt,
                stage=stage.value,
                status=status.value,
                started_at=started_at,
                ended_at=ended_at,
                duration_ms=duration_ms,
                input_hash=input_hash,
                counts=_checked_counts(counts),
                reason=reason,
                error_class=_error_class(error),
            )
        )


def _close(engine: Engine, run_id: int, clock: Clock, **values: Any) -> None:
    runs = schema.runs
    with engine.begin() as connection:
        status = connection.execute(select(runs.c.status).where(runs.c.id == run_id)).scalar()
        if status is None:
            raise LedgerError(f"there is no run {run_id}")
        if status != RunStatus.RUNNING.value:
            raise LedgerError(f"run {run_id} is already {status}")
        connection.execute(
            update(runs).where(runs.c.id == run_id).values(ended_at=clock(), **values)
        )


def complete_run(
    engine: Engine, *, run_id: int, briefing_status: BriefingStatus, clock: Clock = utc_now
) -> None:
    """Close a run that reached its end. Its key will not be run again."""
    _close(
        engine,
        run_id,
        clock,
        status=RunStatus.COMPLETED.value,
        briefing_status=briefing_status.value,
    )


def fail_run(engine: Engine, *, run_id: int, error: BaseException, clock: Clock = utc_now) -> None:
    """Close a run that could not go on. Its key stays free to run again."""
    _close(engine, run_id, clock, status=RunStatus.FAILED.value, error_class=_error_class(error))


def read_run(engine: Engine, *, cadence: Cadence, local_date: date) -> RunRecord | None:
    """What is on record for this key, with the stage results of every attempt."""
    runs, results = schema.runs, schema.stage_results
    with database.reading(engine) as connection:
        run = connection.execute(
            select(runs).where(runs.c.cadence == cadence.value, runs.c.local_date == local_date)
        ).one_or_none()
        if run is None:
            return None
        rows = connection.execute(
            select(results).where(results.c.run_id == run.id).order_by(results.c.id)
        ).all()
    stages = tuple(
        StageRecord(
            attempt=row.attempt,
            stage=Stage(row.stage),
            status=StageStatus(row.status),
            started_at=row.started_at,
            ended_at=row.ended_at,
            duration_ms=row.duration_ms,
            input_hash=row.input_hash,
            counts=json.loads(row.counts),
            reason=row.reason,
            error_class=row.error_class,
        )
        for row in rows
    )
    return RunRecord(
        run_id=run.id,
        cadence=Cadence(run.cadence),
        local_date=run.local_date,
        timezone=run.timezone,
        attempt=run.attempt,
        started_at=run.started_at,
        ended_at=run.ended_at,
        status=RunStatus(run.status),
        briefing_status=None
        if run.briefing_status is None
        else BriefingStatus(run.briefing_status),
        error_class=run.error_class,
        application_version=run.application_version,
        configuration_hash=run.configuration_hash,
        stages=stages,
    )
