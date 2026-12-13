"""The tables of the system of record (ADR-001 decision 4).

This module describes the current schema. The database itself is built by the Alembic
migrations in ``migrations/``; a test fails if the two disagree.

Four tables so far: one row per run, one row per stage of each attempt at a run, one row
per model call, whatever came of it, and one row per screening decision. A later issue
adds delivered items.

**Nothing here holds item text.** A run and a stage are described by names from fixed
lists, times, counts, hashes and the class name of an error. The database refuses a stage
or status outside its list; the ledger refuses the rest before it reaches the database.
"""

from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    Dialect,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.types import TypeDecorator

# Constraint names are fixed so that Alembic's batch mode can find them on SQLite.
NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}
metadata = MetaData(naming_convention=NAMING)


class Cadence(StrEnum):
    DAILY = "daily"


class RunStatus(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"  # the run reached its end, whatever the briefing's own status
    FAILED = "failed"  # the run stopped on an error and may be run again


class BriefingStatus(StrEnum):
    """What a completed run produced (ADR-003)."""

    READY = "ready"
    DEGRADED = "degraded"
    EMPTY = "empty"


class Stage(StrEnum):
    """The stages between opening the ledger and closing it (ADR-001 decision 3)."""

    COLLECT = "collect"
    PREPROCESS = "preprocess"
    SCREEN = "screen"
    SYNTHESISE = "synthesise"
    VALIDATE = "validate"
    EXPORT = "export"


class StageStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"  # recorded; later stages run with what is available
    SKIPPED = "skipped"  # not run, with a reason


class UtcDateTime(TypeDecorator[datetime]):
    """A time stored as ISO-8601 text in UTC.

    SQLite has no time type and drops time zones, so the text is written here, always with
    a ``+00:00`` offset and microseconds, which also makes it sort correctly as text.
    A naive time is refused.
    """

    impl = String(32)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> str | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("a time without a time zone cannot be stored")
        return value.astimezone(UTC).isoformat(timespec="microseconds")

    def process_result_value(self, value: Any, dialect: Dialect) -> datetime | None:
        return None if value is None else datetime.fromisoformat(value)


class DecimalText(TypeDecorator[Decimal]):
    """An exact decimal stored as text. SQLite's own numbers are floating point."""

    impl = String(40)
    cache_ok = True

    def process_bind_param(self, value: Decimal | None, dialect: Dialect) -> str | None:
        return None if value is None else format(value, "f")

    def process_result_value(self, value: Any, dialect: Dialect) -> Decimal | None:
        return None if value is None else Decimal(value)


class CallPurpose(StrEnum):
    """What a model call is for. One purpose in V1 (ADR-005 decision 3)."""

    SYNTHESIS = "synthesis"


class CallStatus(StrEnum):
    SUCCEEDED = "succeeded"
    REFUSED = "refused"  # the model declined; a normal outcome, with what it cost
    BUDGET_REFUSED = "budget_refused"  # stopped by the budget check; nothing was sent
    FAILED = "failed"  # the provider failed, or the answer could not be used


class ScreeningDecision(StrEnum):
    PASS = "pass"  # noqa: S105 - a decision, not a credential
    QUARANTINE = "quarantine"


def _one_of(column: str, enum: type[StrEnum], name: str, *, optional: bool = False) -> Any:
    values = ", ".join(f"'{member.value}'" for member in enum)
    rule = f"{column} IN ({values})"
    return CheckConstraint(f"{column} IS NULL OR {rule}" if optional else rule, name=name)


def _pk() -> Column[int]:
    return Column("id", Integer, primary_key=True, autoincrement=True)


runs = Table(
    "runs",
    metadata,
    _pk(),
    Column("cadence", String(20), nullable=False),
    # The date the run is for, in `timezone`. With the cadence it is the idempotency key.
    Column("local_date", Date, nullable=False),
    Column("timezone", String(64), nullable=False),
    # 1 for the first attempt; raised each time a failed or interrupted run is taken over.
    Column("attempt", Integer, nullable=False),
    Column("started_at", UtcDateTime, nullable=False),
    Column("ended_at", UtcDateTime),
    Column("status", String(20), nullable=False),
    Column("briefing_status", String(20)),
    Column("error_class", String(100)),
    Column("application_version", String(50), nullable=False),
    Column("configuration_hash", String(64), nullable=False),
    UniqueConstraint("cadence", "local_date", name="uq_runs_key"),
    _one_of("cadence", Cadence, "cadence"),
    _one_of("status", RunStatus, "status"),
    _one_of("briefing_status", BriefingStatus, "briefing_status", optional=True),
    CheckConstraint("attempt >= 1", name="attempt_positive"),
    CheckConstraint("(status = 'running') = (ended_at IS NULL)", name="ended_when_not_running"),
    CheckConstraint(
        "(status = 'completed') = (briefing_status IS NOT NULL)", name="briefing_when_completed"
    ),
)

stage_results = Table(
    "stage_results",
    metadata,
    _pk(),
    Column("run_id", ForeignKey("runs.id"), nullable=False),
    Column("attempt", Integer, nullable=False),
    Column("stage", String(20), nullable=False),
    Column("status", String(20), nullable=False),
    Column("started_at", UtcDateTime, nullable=False),
    Column("ended_at", UtcDateTime, nullable=False),
    Column("duration_ms", Integer, nullable=False),
    # SHA-256 of what the stage was given, so two runs can be compared without the text.
    Column("input_hash", String(64)),
    Column("counts", Text, nullable=False),  # a JSON object of name to count
    Column("reason", String(64)),  # a short code, for a skipped or failed stage
    Column("error_class", String(100)),
    UniqueConstraint("run_id", "attempt", "stage", name="uq_stage_results_once"),
    _one_of("stage", Stage, "stage"),
    _one_of("status", StageStatus, "status"),
    CheckConstraint("duration_ms >= 0", name="duration_not_negative"),
)

# Every model call, including one the budget check refused and one that failed (ADR-005
# decision 6). The budget is worked out from this table alone. It holds no prompt and no
# answer: a request is known by its hash.
model_calls = Table(
    "model_calls",
    metadata,
    _pk(),
    Column("run_id", ForeignKey("runs.id"), nullable=False),
    Column("attempt", Integer, nullable=False),
    Column("purpose", String(30), nullable=False),
    Column("prompt_version", String(50), nullable=False),
    Column("provider", String(50), nullable=False),
    Column("model", String(100), nullable=False),
    Column("effort", String(10), nullable=False),
    Column("max_output_tokens", Integer, nullable=False),
    # SHA-256 of everything that determines the answer.
    Column("request_hash", String(64), nullable=False),
    Column("tokens_in", Integer, nullable=False),
    Column("tokens_out", Integer, nullable=False),
    # What the call cost as far as is known, and the most it could have cost, in US dollars.
    Column("cost_usd", DecimalText, nullable=False),
    Column("worst_case_usd", DecimalText, nullable=False),
    # The date the prices used were checked (ADR-005 decision 7).
    Column("prices_verified_on", Date, nullable=False),
    Column("latency_ms", Integer),
    Column("status", String(20), nullable=False),
    Column("error_class", String(100)),
    Column("created_at", UtcDateTime, nullable=False),
    _one_of("purpose", CallPurpose, "purpose"),
    _one_of("status", CallStatus, "status"),
    CheckConstraint(
        "tokens_in >= 0 AND tokens_out >= 0 AND max_output_tokens > 0", name="tokens_not_negative"
    ),
)

# What screening decided for each item of an attempt (RFC section 7.1). It holds no item
# text: an item is known by its source and identifier, and what was screened by a hash.
# When screening was unavailable there are no rows, so nothing can be read as passed.
screening_decisions = Table(
    "screening_decisions",
    metadata,
    _pk(),
    Column("run_id", ForeignKey("runs.id"), nullable=False),
    Column("attempt", Integer, nullable=False),
    Column("source", String(30), nullable=False),
    Column("item_id", String(64), nullable=False),
    # SHA-256 of the preprocessed fields that were screened.
    Column("content_hash", String(64), nullable=False),
    Column("screener", String(50), nullable=False),
    Column("screener_version", String(50), nullable=False),
    # A classifier's score and the threshold it was held to. Rules have neither.
    Column("score", Float),
    Column("threshold", Float),
    Column("decision", String(20), nullable=False),
    Column("reason_code", String(64)),  # a short code, for a quarantine
    Column("created_at", UtcDateTime, nullable=False),
    UniqueConstraint("run_id", "attempt", "source", "item_id", name="uq_screening_decisions_once"),
    _one_of("decision", ScreeningDecision, "decision"),
    CheckConstraint(
        "(decision = 'quarantine') = (reason_code IS NOT NULL)", name="reason_when_quarantined"
    ),
)
