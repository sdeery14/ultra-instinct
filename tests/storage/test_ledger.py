"""The run ledger: one run per cadence and local date, each stage on record, and no item
text anywhere (ADR-001 decisions 4, 5 and 9).

Offline, with an injected clock.
"""

import json
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import Engine, func, select, text
from sqlalchemy.exc import IntegrityError

from ultra_instinct.storage import database, ledger, schema
from ultra_instinct.storage.ledger import LedgerError, RunStart
from ultra_instinct.storage.schema import BriefingStatus, Cadence, RunStatus, Stage, StageStatus

ZONE = "America/New_York"
DAY = date(2026, 12, 14)
NOW = datetime(2026, 12, 14, 11, 30, tzinfo=UTC)
HASH = "a" * 64
OTHER_HASH = "b" * 64
# Stands for text from a source: a calendar title, a headline, a purchase name.
ITEM_TEXT = "Dentist appointment for the owner at 3pm"


class Clock:
    """Each reading is one second after the last."""

    def __init__(self, start: datetime = NOW) -> None:
        self.now = start

    def __call__(self) -> datetime:
        self.now += timedelta(seconds=1)
        return self.now


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    engine = database.create_database_engine(tmp_path / "test.sqlite3")
    database.upgrade(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def clock() -> Clock:
    return Clock()


def start(engine: Engine, clock: Clock, day: date = DAY, **changes: Any) -> RunStart:
    values: dict[str, Any] = {
        "cadence": Cadence.DAILY,
        "local_date": day,
        "timezone": ZONE,
        "application_version": "0.0.0",
        "configuration_hash": HASH,
        "clock": clock,
    }
    return ledger.start_run(engine, **(values | changes))


def stage(
    engine: Engine,
    run_id: int,
    name: Stage = Stage.COLLECT,
    status: StageStatus = StageStatus.SUCCEEDED,
    **changes: Any,
) -> None:
    values: dict[str, Any] = {
        "run_id": run_id,
        "stage": name,
        "status": status,
        "started_at": NOW,
        "ended_at": NOW + timedelta(milliseconds=1500),
    }
    ledger.record_stage(engine, **(values | changes))


def read(engine: Engine, day: date = DAY) -> ledger.RunRecord:
    record = ledger.read_run(engine, cadence=Cadence.DAILY, local_date=day)
    assert record is not None
    return record


def rows(engine: Engine) -> dict[str, int]:
    with engine.connect() as connection:
        return {
            name: connection.execute(select(func.count()).select_from(table)).scalar_one()
            for name, table in schema.metadata.tables.items()
        }


def everything_stored(engine: Engine) -> str:
    """Every value in every row, as text."""
    with engine.connect() as connection:
        return json.dumps(
            [
                [list(map(str, row)) for row in connection.execute(select(table)).all()]
                for table in schema.metadata.tables.values()
            ]
        )


# --- the local date ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        ("2026-12-14T11:30:00+00:00", date(2026, 12, 14)),  # the morning run
        # Late evening in New York: the UTC date has moved on, the local date has not.
        ("2026-12-15T03:00:00+00:00", date(2026, 12, 14)),
        ("2026-12-15T04:59:59+00:00", date(2026, 12, 14)),
        ("2026-12-15T05:00:00+00:00", date(2026, 12, 15)),  # local midnight, in winter
        # The same instant, however the caller's clock states it.
        ("2026-12-15T12:00:00+09:00", date(2026, 12, 14)),
        # Clocks went forward on 14 March 2027. Local midnight is 04:00 UTC from then on.
        ("2027-03-14T04:30:00+00:00", date(2027, 3, 13)),  # 23:30 the day before, still winter
        ("2027-03-15T03:59:59+00:00", date(2027, 3, 14)),
        ("2027-03-15T04:30:00+00:00", date(2027, 3, 15)),  # 00:30; in winter time, 23:30 on 14th
        # Clocks went back on 1 November 2026. Local midnight is 05:00 UTC again.
        ("2026-11-01T03:59:59+00:00", date(2026, 10, 31)),
        ("2026-11-01T04:00:00+00:00", date(2026, 11, 1)),  # midnight, still summer time
        ("2026-11-02T04:30:00+00:00", date(2026, 11, 1)),  # 23:30; in summer time, 00:30 on 2nd
        ("2026-11-02T05:00:00+00:00", date(2026, 11, 2)),
    ],
)
def test_the_local_date_is_the_date_in_the_configured_time_zone(now: str, expected: date) -> None:
    assert ledger.local_date(datetime.fromisoformat(now), ZONE) == expected


def test_the_local_date_follows_the_zone_given_not_the_hosts() -> None:
    moment = datetime(2026, 12, 14, 23, 30, tzinfo=UTC)
    assert ledger.local_date(moment, "America/New_York") == date(2026, 12, 14)
    assert ledger.local_date(moment, "Asia/Tokyo") == date(2026, 12, 15)
    assert ledger.local_date(moment, "UTC") == date(2026, 12, 14)
    # A fixed offset on the caller's clock changes nothing.
    there = moment.astimezone(timezone(timedelta(hours=-8)))
    assert ledger.local_date(there, "Asia/Tokyo") == date(2026, 12, 15)


def test_a_time_without_a_time_zone_has_no_local_date() -> None:
    with pytest.raises(ValueError, match="time zone"):
        ledger.local_date(datetime(2026, 12, 14, 11, 30), ZONE)


# --- one run per key --------------------------------------------------------------------------


def test_a_run_is_opened_recorded_and_closed(engine: Engine, clock: Clock) -> None:
    started = start(engine, clock)
    assert started == RunStart(started.run_id, attempt=1, proceed=True, previous_status=None)
    assert not started.interrupted
    stage(engine, started.run_id, Stage.COLLECT, input_hash=HASH, counts={"sources": 3, "items": 9})
    stage(engine, started.run_id, Stage.SCREEN, StageStatus.SKIPPED, reason="real_data_off")
    ledger.complete_run(
        engine, run_id=started.run_id, briefing_status=BriefingStatus.READY, clock=clock
    )

    record = read(engine)
    assert record.status is RunStatus.COMPLETED
    assert record.briefing_status is BriefingStatus.READY
    assert (record.cadence, record.local_date, record.timezone) == (Cadence.DAILY, DAY, ZONE)
    assert record.started_at == NOW + timedelta(seconds=1)
    assert record.ended_at == NOW + timedelta(seconds=2)
    assert (record.application_version, record.configuration_hash) == ("0.0.0", HASH)
    collect, screen = record.stages
    assert (collect.stage, collect.status, collect.duration_ms) == (
        Stage.COLLECT,
        StageStatus.SUCCEEDED,
        1500,
    )
    assert (collect.input_hash, collect.counts) == (HASH, {"items": 9, "sources": 3})
    assert (screen.status, screen.reason, screen.input_hash) == (
        StageStatus.SKIPPED,
        "real_data_off",
        None,
    )


def test_a_completed_key_is_not_run_again(engine: Engine, clock: Clock) -> None:
    first = start(engine, clock)
    stage(engine, first.run_id)
    ledger.complete_run(
        engine, run_id=first.run_id, briefing_status=BriefingStatus.DEGRADED, clock=clock
    )
    before = (read(engine), rows(engine), everything_stored(engine))

    again = start(engine, clock, configuration_hash=OTHER_HASH, application_version="9.9.9")

    assert again == RunStart(
        first.run_id, attempt=1, proceed=False, previous_status=RunStatus.COMPLETED
    )
    assert not again.interrupted
    assert (read(engine), rows(engine), everything_stored(engine)) == before


def test_each_local_date_is_its_own_run(engine: Engine, clock: Clock) -> None:
    first = start(engine, clock, DAY)
    ledger.complete_run(engine, run_id=first.run_id, briefing_status=BriefingStatus.READY)
    second = start(engine, clock, DAY + timedelta(days=1))
    assert second.proceed
    assert second.run_id != first.run_id
    assert rows(engine)["runs"] == 2


def test_the_database_itself_refuses_a_second_run_for_a_key(engine: Engine, clock: Clock) -> None:
    start(engine, clock)
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO runs (cadence, local_date, timezone, attempt, started_at, status, "
                "application_version, configuration_hash) VALUES ('daily', '2026-12-14', "
                "'UTC', 1, '2026-12-14T11:30:00.000000+00:00', 'running', '0.0.0', :hash)"
            ),
            {"hash": HASH},
        )


# --- failed and interrupted runs --------------------------------------------------------------


def test_a_failed_run_can_be_run_again_and_its_first_attempt_stays_on_record(
    engine: Engine, clock: Clock
) -> None:
    first = start(engine, clock)
    stage(engine, first.run_id, Stage.COLLECT)
    ledger.fail_run(engine, run_id=first.run_id, error=OSError(ITEM_TEXT), clock=clock)
    failed = read(engine)
    assert (failed.status, failed.error_class, failed.briefing_status) == (
        RunStatus.FAILED,
        "OSError",
        None,
    )
    assert failed.ended_at is not None

    second = start(engine, clock, configuration_hash=OTHER_HASH)
    assert second == RunStart(
        first.run_id, attempt=2, proceed=True, previous_status=RunStatus.FAILED
    )
    assert not second.interrupted
    running = read(engine)
    assert (running.status, running.attempt, running.ended_at, running.error_class) == (
        RunStatus.RUNNING,
        2,
        None,
        None,
    )
    assert running.configuration_hash == OTHER_HASH

    # The same stage is recorded again, for the new attempt.
    stage(engine, second.run_id, Stage.COLLECT)
    ledger.complete_run(engine, run_id=second.run_id, briefing_status=BriefingStatus.READY)
    assert [(s.attempt, s.stage) for s in read(engine).stages] == [
        (1, Stage.COLLECT),
        (2, Stage.COLLECT),
    ]
    assert rows(engine)["runs"] == 1


def test_an_interrupted_run_is_reported_and_taken_over(engine: Engine, clock: Clock) -> None:
    # The process died after two stages: the run is still `running` and nothing closed it.
    first = start(engine, clock)
    stage(engine, first.run_id, Stage.COLLECT)
    stage(engine, first.run_id, Stage.PREPROCESS)

    second = start(engine, clock)

    assert second.interrupted
    assert second == RunStart(
        first.run_id, attempt=2, proceed=True, previous_status=RunStatus.RUNNING
    )
    record = read(engine)
    assert (record.status, record.attempt) == (RunStatus.RUNNING, 2)
    # What the dead attempt got through is still on record, and tells where it stopped.
    assert [(s.attempt, s.stage) for s in record.stages] == [
        (1, Stage.COLLECT),
        (1, Stage.PREPROCESS),
    ]


def test_a_failed_stage_is_recorded_and_the_run_goes_on(engine: Engine, clock: Clock) -> None:
    started = start(engine, clock)
    stage(
        engine,
        started.run_id,
        Stage.COLLECT,
        StageStatus.FAILED,
        reason="source_unreachable",
        error=TimeoutError(ITEM_TEXT),
    )
    stage(engine, started.run_id, Stage.PREPROCESS)
    ledger.complete_run(engine, run_id=started.run_id, briefing_status=BriefingStatus.DEGRADED)
    record = read(engine)
    assert record.status is RunStatus.COMPLETED
    assert [(s.stage, s.status) for s in record.stages] == [
        (Stage.COLLECT, StageStatus.FAILED),
        (Stage.PREPROCESS, StageStatus.SUCCEEDED),
    ]
    assert (record.stages[0].reason, record.stages[0].error_class) == (
        "source_unreachable",
        "TimeoutError",
    )


# --- what the ledger refuses ------------------------------------------------------------------


def test_a_stage_is_recorded_once_per_attempt(engine: Engine, clock: Clock) -> None:
    started = start(engine, clock)
    stage(engine, started.run_id, Stage.COLLECT)
    with pytest.raises(LedgerError, match="already recorded"):
        stage(engine, started.run_id, Stage.COLLECT)
    assert rows(engine)["stage_results"] == 1


def test_a_stage_is_recorded_only_while_the_run_is_open(engine: Engine, clock: Clock) -> None:
    with pytest.raises(LedgerError, match="no run"):
        stage(engine, 999)
    started = start(engine, clock)
    ledger.complete_run(engine, run_id=started.run_id, briefing_status=BriefingStatus.EMPTY)
    with pytest.raises(LedgerError, match="completed"):
        stage(engine, started.run_id)
    assert rows(engine)["stage_results"] == 0


def test_a_run_is_closed_once(engine: Engine, clock: Clock) -> None:
    started = start(engine, clock)
    ledger.complete_run(engine, run_id=started.run_id, briefing_status=BriefingStatus.READY)
    with pytest.raises(LedgerError, match="already completed"):
        ledger.fail_run(engine, run_id=started.run_id, error=RuntimeError())
    with pytest.raises(LedgerError, match="already completed"):
        ledger.complete_run(engine, run_id=started.run_id, briefing_status=BriefingStatus.EMPTY)
    with pytest.raises(LedgerError, match="no run"):
        ledger.complete_run(engine, run_id=999, briefing_status=BriefingStatus.READY)
    assert read(engine).briefing_status is BriefingStatus.READY


def test_a_stage_cannot_end_before_it_starts(engine: Engine, clock: Clock) -> None:
    started = start(engine, clock)
    with pytest.raises(LedgerError, match="before it starts"):
        stage(engine, started.run_id, ended_at=NOW - timedelta(seconds=1))


NEW_YORK = ZoneInfo(ZONE)


@pytest.mark.parametrize(
    ("started_at", "ended_at"),
    [
        # Clocks go back at 02:00 on 1 November 2026: 01:59:59 in summer time is followed,
        # two seconds later, by 01:00:01 in winter time. The wall clock went backwards.
        (
            datetime(2026, 11, 1, 1, 59, 59, tzinfo=NEW_YORK, fold=0),
            datetime(2026, 11, 1, 1, 0, 1, tzinfo=NEW_YORK, fold=1),
        ),
        # Clocks go forward at 02:00 on 14 March 2027: 01:59:59 is followed, two seconds
        # later, by 03:00:01. The wall clock jumped an hour.
        (
            datetime(2027, 3, 14, 1, 59, 59, tzinfo=NEW_YORK),
            datetime(2027, 3, 14, 3, 0, 1, tzinfo=NEW_YORK),
        ),
        # The same two seconds, stated in two different zones.
        (
            datetime(2026, 12, 14, 6, 30, 0, tzinfo=NEW_YORK),
            datetime(2026, 12, 14, 11, 30, 2, tzinfo=UTC),
        ),
    ],
    ids=["clocks go back", "clocks go forward", "two zones"],
)
def test_a_stages_duration_is_real_time_whatever_the_clock_on_the_wall_did(
    engine: Engine, clock: Clock, started_at: datetime, ended_at: datetime
) -> None:
    assert ended_at.astimezone(UTC) - started_at.astimezone(UTC) == timedelta(seconds=2)
    started = start(engine, clock)
    stage(engine, started.run_id, started_at=started_at, ended_at=ended_at)
    recorded = read(engine).stages[0]
    assert recorded.duration_ms == 2000
    assert recorded.ended_at - recorded.started_at == timedelta(seconds=2)
    # Stored as the instant, in UTC. (Compared in UTC: a time in the repeated hour never
    # equals a time in another zone.)
    assert recorded.started_at == started_at.astimezone(UTC)
    assert recorded.ended_at == ended_at.astimezone(UTC)


def test_a_stage_that_really_ends_first_is_refused_across_a_clock_change(
    engine: Engine, clock: Clock
) -> None:
    # The wall clock reads later, but the instant is two seconds earlier.
    started = start(engine, clock)
    with pytest.raises(LedgerError, match="before it starts"):
        stage(
            engine,
            started.run_id,
            started_at=datetime(2026, 11, 1, 1, 0, 1, tzinfo=NEW_YORK, fold=1),
            ended_at=datetime(2026, 11, 1, 1, 59, 59, tzinfo=NEW_YORK, fold=0),
        )


@pytest.mark.parametrize("which", ["started_at", "ended_at"])
def test_a_stages_times_need_a_time_zone(engine: Engine, clock: Clock, which: str) -> None:
    started = start(engine, clock)
    naive: dict[str, Any] = {which: datetime(2026, 12, 14, 11, 30)}
    with pytest.raises(LedgerError, match="time zone"):
        stage(engine, started.run_id, **naive)
    assert rows(engine)["stage_results"] == 0


def test_a_skipped_stage_needs_a_reason(engine: Engine, clock: Clock) -> None:
    started = start(engine, clock)
    with pytest.raises(LedgerError, match="needs a reason"):
        stage(engine, started.run_id, Stage.SCREEN, StageStatus.SKIPPED)


def test_a_time_without_a_time_zone_is_not_stored(engine: Engine) -> None:
    naive = lambda: datetime(2026, 12, 14, 11, 30)  # noqa: E731
    with pytest.raises(Exception, match="time zone"):
        start(engine, naive)  # type: ignore[arg-type]
    assert rows(engine)["runs"] == 0


def test_the_database_refuses_a_stage_or_status_outside_its_list(
    engine: Engine, clock: Clock
) -> None:
    started = start(engine, clock)
    for column, value in (("stage", "deliver"), ("status", "partial")):
        values = {"stage": "collect", "status": "succeeded"} | {column: value}
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO stage_results (run_id, attempt, stage, status, started_at, "
                    "ended_at, duration_ms, counts) VALUES (:run, 1, :stage, :status, "
                    "'2026-12-14T11:30:00.000000+00:00', '2026-12-14T11:30:01.000000+00:00', "
                    "1000, '{}')"
                ),
                {"run": started.run_id, **values},
            )
    with pytest.raises(IntegrityError), engine.begin() as connection:
        # A run cannot be marked completed without saying what it produced.
        connection.execute(
            text("UPDATE runs SET status = 'completed', ended_at = started_at WHERE id = :run"),
            {"run": started.run_id},
        )


# --- no item text -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "changes",
    [
        {"reason": ITEM_TEXT},
        {"reason": "Source Unreachable"},
        {"input_hash": ITEM_TEXT},
        {"input_hash": "A" * 64},
        {"counts": {ITEM_TEXT: 1}},
        {"counts": {"items": ITEM_TEXT}},
        {"counts": {"items": -1}},
        {"counts": {"items": True}},
        {"counts": {"items": 1.5}},
    ],
    ids=lambda c: f"{next(iter(c))}",
)
def test_a_stage_cannot_carry_free_text(
    engine: Engine, clock: Clock, changes: dict[str, Any]
) -> None:
    started = start(engine, clock)
    with pytest.raises(LedgerError) as caught:
        stage(engine, started.run_id, **changes)
    assert rows(engine)["stage_results"] == 0
    # And the refusal does not repeat the text either.
    assert ITEM_TEXT not in str(caught.value)


def test_the_configuration_hash_must_be_a_hash(engine: Engine, clock: Clock) -> None:
    with pytest.raises(LedgerError, match="SHA-256"):
        start(engine, clock, configuration_hash=ITEM_TEXT)
    assert rows(engine)["runs"] == 0


def test_an_errors_message_is_never_stored(engine: Engine, clock: Clock) -> None:
    class OddError(Exception):
        pass

    OddError.__qualname__ = ITEM_TEXT  # a class name that is not shaped like one
    started = start(engine, clock)
    stage(engine, started.run_id, Stage.COLLECT, StageStatus.FAILED, error=ValueError(ITEM_TEXT))
    stage(engine, started.run_id, Stage.PREPROCESS, StageStatus.FAILED, error=OddError(ITEM_TEXT))
    ledger.fail_run(engine, run_id=started.run_id, error=KeyError(ITEM_TEXT))
    record = read(engine)
    assert [s.error_class for s in record.stages] == ["ValueError", "Exception"]
    assert record.error_class == "KeyError"
    assert ITEM_TEXT not in everything_stored(engine)


def test_no_item_text_is_stored_in_the_ledger(engine: Engine, clock: Clock) -> None:
    # A whole run that handled the text, recorded the way a stage records it.
    started = start(engine, clock)
    stage(
        engine,
        started.run_id,
        Stage.COLLECT,
        input_hash=ledger.hash_input({"title": ITEM_TEXT}),
        counts={"items": 1},
    )
    stage(
        engine,
        started.run_id,
        Stage.SCREEN,
        StageStatus.FAILED,
        reason="classifier_unavailable",
        error=RuntimeError(ITEM_TEXT),
    )
    ledger.complete_run(engine, run_id=started.run_id, briefing_status=BriefingStatus.DEGRADED)
    stored = everything_stored(engine)
    assert ITEM_TEXT not in stored
    for word in ITEM_TEXT.split():
        assert word not in stored
    # No column of either table is meant for text from a source.
    columns = {c.name for t in schema.metadata.tables.values() for c in t.columns}
    assert not columns & {"text", "title", "content", "payload", "message", "error", "detail"}


def test_an_input_hash_is_stable_and_tells_inputs_apart() -> None:
    first = ledger.hash_input({"b": [1, 2], "a": "é"})
    assert first == ledger.hash_input({"a": "é", "b": [1, 2]})
    assert first != ledger.hash_input({"a": "é", "b": [2, 1]})
    assert len(first) == 64
    assert first == first.lower()


def test_reading_a_key_with_no_run_gives_nothing(engine: Engine) -> None:
    assert ledger.read_run(engine, cadence=Cadence.DAILY, local_date=DAY) is None
