"""One daily run, start to finish (ADR-001 decisions 1, 3, 5, 6 and 9).

The stages are plain functions called in order: ledger, collect, preprocess, screen,
synthesise, validate, export, close. Each is recorded in the ledger as it ends.

**A failed stage does not stop the run.** A source that cannot be read is a section
marked unavailable. Screening or synthesis that cannot run means a briefing without
cross-domain notes, with the reason stated. The run itself fails only when no valid
briefing can be written; its key then stays free to run again.

**A completed day is not run again.** A second run for the same local date reads
nothing, calls nothing and writes nothing (decision 5). A run that starts late still
writes today's file; past days are never filled in (decision 6).

**With the real-data setting off**, as it is for all of M1, preprocessing, screening and
synthesis are recorded as skipped and no model is called. Nothing but the collected
sections is in the briefing.

**Logs are JSON lines of identifiers, hashes, counts and decisions** (decision 9). No log
line holds item text, a reason written for the reader, or an error's message: only the
class of an error is logged.

The caller holds the run lock. On the host that is ``flock`` around the service (ADR-001
decision 2); nothing here takes one.
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, TextIO

import httpx
from sqlalchemy import Engine

from ultra_instinct import __version__, synthesis
from ultra_instinct.briefing import export as exporting
from ultra_instinct.briefing.compose import ComposeError, briefing_identifier, compose
from ultra_instinct.model.client import ModelClient, ModelClientError
from ultra_instinct.preprocessing import preprocess
from ultra_instinct.screening import stage as screening
from ultra_instinct.screening.screener import Screener
from ultra_instinct.settings import Settings
from ultra_instinct.sources import ai_briefing, calendar_snapshot, projectbudget
from ultra_instinct.sources.records import Item, Source, SourceResult, unavailable
from ultra_instinct.storage import ledger
from ultra_instinct.storage.schema import BriefingStatus, Cadence, Stage, StageStatus

# Exit statuses. A degraded briefing was still written, so a scheduler should treat 3 as
# a run that did its job.
EXIT_OK = 0
EXIT_FAILED = 1
EXIT_DEGRADED = 3

# Reason codes for the ledger, beyond those the stages themselves give.
ADAPTER_ERROR = "adapter_error"
PREPROCESS_FAILED = "preprocess_failed"
NO_SCREENER = "no_screener"
MODEL_NOT_CONFIGURED = "model_not_configured"
NOTES_REFUSED = "notes_refused"
NOT_VALID = "not_valid"

# Sentences for the reader. Fixed words: nothing from an item, a model or an error.
_ADAPTER_REASONS = {
    Source.AI_BRIEFING: "AI Briefing could not be read.",
    Source.CALENDAR: "The calendar could not be read.",
    Source.PURCHASES: "ProjectBudget could not be read.",
}
_NOT_PREPARED = "Cross-domain notes were skipped: the items could not be prepared for screening."
_NOT_SCREENED = "Cross-domain notes were skipped: screening could not run."

Clock = Callable[[], datetime]
Log = Callable[..., None]


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Sources:
    """Where each source is read from. Deployment facts, from the environment."""

    ai_briefing_directory: Path | None
    calendar_directory: Path | None
    projectbudget_url: str | None
    projectbudget_token: str | None
    # Replaces the network in tests.
    projectbudget_transport: httpx.BaseTransport | None = None


@dataclass(frozen=True)
class RunOutcome:
    exit_status: int
    run_id: int
    attempt: int
    # ``None`` when the run failed, or when the day had already completed.
    briefing_status: BriefingStatus | None
    already_completed: bool = False


def json_log(stream: TextIO, clock: Clock = utc_now) -> Log:
    """A log that writes one JSON object to a line.

    A value is a name from the code, a number, a hash, an identifier or a small mapping of
    counts. Callers never pass item text, a reader's sentence or an error's message.
    """

    def log(event: str, **fields: Any) -> None:
        line = {"ts": clock().astimezone(UTC).isoformat(), "event": event, **fields}
        stream.write(json.dumps(line, sort_keys=True, default=str) + "\n")
        stream.flush()

    return log


def _collect_one(source: Source, read: Callable[[], SourceResult]) -> tuple[SourceResult, Any]:
    """One source's result. An adapter reports an unreadable source itself and raises
    nothing; if one raises anyway, the source is unavailable and the error is returned."""
    try:
        return read(), None
    except Exception as error:
        return unavailable(source, ADAPTER_ERROR, _ADAPTER_REASONS[source]), error


def run_daily(
    *,
    engine: Engine,
    settings: Settings,
    sources: Sources,
    export_directory: Path,
    log: Log,
    clock: Clock = utc_now,
    screener: Screener | None = None,
    sdk: Callable[[], Any] | None = None,
) -> RunOutcome:
    """Produce today's briefing, unless today's run has already completed.

    ``screener`` and ``sdk`` matter only when the real-data setting is on. ``sdk`` builds
    the provider's client when a call is about to be made, and not before.
    """
    now = clock()
    local_date = ledger.local_date(now, settings.timezone)
    start = ledger.start_run(
        engine,
        cadence=Cadence.DAILY,
        local_date=local_date,
        timezone=settings.timezone,
        application_version=__version__,
        configuration_hash=ledger.hash_input(settings.model_dump(mode="json", by_alias=True)),
        clock=clock,
    )
    run_id, attempt = start.run_id, start.attempt
    identity = {"run_id": run_id, "attempt": attempt, "cadence": Cadence.DAILY.value}
    if not start.proceed:
        log("run_already_completed", local_date=local_date.isoformat(), **identity)
        return RunOutcome(EXIT_OK, run_id, attempt, None, already_completed=True)
    log(
        "run_started",
        local_date=local_date.isoformat(),
        timezone=settings.timezone,
        took_over=None if start.previous_status is None else start.previous_status.value,
        real_data=settings.real_data.screen_and_synthesise,
        **identity,
    )

    def record(
        stage: Stage,
        status: StageStatus,
        started: datetime,
        *,
        reason: str | None = None,
        counts: Mapping[str, int] | None = None,
        input_hash: str | None = None,
        error: BaseException | None = None,
    ) -> None:
        ledger.record_stage(
            engine,
            run_id=run_id,
            stage=stage,
            status=status,
            started_at=started,
            ended_at=max(clock(), started),
            input_hash=input_hash,
            counts=counts,
            reason=reason,
            error=error,
        )
        log(
            "stage",
            stage=stage.value,
            status=status.value,
            reason=reason,
            counts=dict(counts or {}),
            input_hash=input_hash,
            error_class=None if error is None else type(error).__name__,
            **identity,
        )

    try:
        # --- collect ---------------------------------------------------------------
        started = clock()
        readers: tuple[tuple[Source, Callable[[], SourceResult]], ...] = (
            (Source.CALENDAR, lambda: calendar_snapshot.collect(sources.calendar_directory, now)),
            (Source.AI_BRIEFING, lambda: ai_briefing.collect(sources.ai_briefing_directory, now)),
            (
                Source.PURCHASES,
                lambda: projectbudget.collect(
                    sources.projectbudget_url,
                    sources.projectbudget_token,
                    transport=sources.projectbudget_transport,
                ),
            ),
        )
        results: list[SourceResult] = []
        raised: BaseException | None = None
        for source, read in readers:
            result, error = _collect_one(source, read)
            results.append(result)
            raised = raised or error
            log(
                "source",
                source=source.value,
                available=result.available,
                items=len(result.items),
                reason=result.reason_code,
                error_class=None if error is None else type(error).__name__,
                **identity,
            )
        collected = [item for result in results for item in result.items]
        record(
            Stage.COLLECT,
            StageStatus.FAILED if raised else StageStatus.SUCCEEDED,
            started,
            reason=ADAPTER_ERROR if raised else None,
            counts={
                "items": len(collected),
                "sources_unavailable": sum(1 for result in results if not result.available),
            },
            error=raised,
        )

        # --- preprocess, screen, synthesise ------------------------------------------
        notes: tuple[Mapping[str, Any], ...] = ()
        quarantined: list[tuple[Source, str]] = []
        reasons: list[str] = []
        if not settings.real_data.screen_and_synthesise:
            for stage in (Stage.PREPROCESS, Stage.SCREEN, Stage.SYNTHESISE):
                record(stage, StageStatus.SKIPPED, clock(), reason=synthesis.REAL_DATA_OFF)
        else:
            notes, quarantined, reasons = _notes(
                engine=engine,
                settings=settings,
                run_id=run_id,
                attempt=attempt,
                results=results,
                screener=screener,
                sdk=sdk,
                clock=clock,
                record=record,
                log=log,
                identity=identity,
                local_date=local_date,
            )

        # --- validate ----------------------------------------------------------------
        started = clock()
        briefing_id = briefing_identifier(local_date, attempt)

        def composed(with_notes: tuple[Mapping[str, Any], ...], why: list[str]) -> dict[str, Any]:
            return compose(
                briefing_id=briefing_id,
                local_date=local_date,
                timezone=settings.timezone,
                generated_at=clock(),
                results=results,
                quarantined=quarantined,
                notes=with_notes,
                reasons=why,
            )

        refused = False
        try:
            document = composed(notes, reasons)
        except ComposeError:
            if not notes:
                raise
            # The notes cannot be placed: one cites an identifier that two shown items
            # share, for example. The briefing goes out without them.
            refused = True
            reasons.append(synthesis.REASONS[synthesis.INVALID_OUTPUT])
            document = composed((), reasons)
        problems = exporting.problems(document)
        counts = {
            "notes": len(document["synthesis_notes"]),
            "quarantine_notices": len(document["quarantine_notices"]),
            "degraded_reasons": len(document["degraded_reasons"]),
            "problems": len(problems),
        }
        if problems:
            record(Stage.VALIDATE, StageStatus.FAILED, started, reason=NOT_VALID, counts=counts)
            # Where the document fails and which rule it breaks; never the value.
            log("briefing_not_valid", problems=problems[:5], **identity)
            raise exporting.ExportError("the briefing is not valid")
        record(
            Stage.VALIDATE,
            StageStatus.SUCCEEDED,
            started,
            reason=NOTES_REFUSED if refused else None,
            counts=counts,
        )

        # --- export ------------------------------------------------------------------
        started = clock()
        data = exporting.file_bytes(document)
        try:
            exporting.export(document, export_directory)
        except exporting.ExportError as error:
            record(Stage.EXPORT, StageStatus.FAILED, started, error=error)
            raise
        record(
            Stage.EXPORT,
            StageStatus.SUCCEEDED,
            started,
            input_hash=ledger.hash_input(document),
            counts={"bytes": len(data)},
        )

        # --- close -------------------------------------------------------------------
        status = BriefingStatus(document["status"])
        ledger.complete_run(engine, run_id=run_id, briefing_status=status, clock=clock)
        exit_status = EXIT_DEGRADED if status is BriefingStatus.DEGRADED else EXIT_OK
        log(
            "run_completed",
            briefing_id=briefing_id,
            briefing_status=status.value,
            exit_status=exit_status,
            **identity,
        )
        return RunOutcome(exit_status, run_id, attempt, status)
    except Exception as error:
        # The run cannot go on. Its key stays free, so the next start tries again.
        ledger.fail_run(engine, run_id=run_id, error=error, clock=clock)
        log("run_failed", error_class=type(error).__name__, exit_status=EXIT_FAILED, **identity)
        return RunOutcome(EXIT_FAILED, run_id, attempt, None)


def _notes(
    *,
    engine: Engine,
    settings: Settings,
    run_id: int,
    attempt: int,
    results: list[SourceResult],
    screener: Screener | None,
    sdk: Callable[[], Any] | None,
    clock: Clock,
    record: Callable[..., None],
    log: Log,
    identity: Mapping[str, Any],
    local_date: date,
) -> tuple[tuple[Mapping[str, Any], ...], list[tuple[Source, str]], list[str]]:
    """Preprocess, screen and synthesise. Returns the notes, the items screening held
    back, and the reasons to give the reader. Raises nothing for a stage that fails."""
    collected = [item for result in results for item in result.items]

    def skip(stages: tuple[Stage, ...], reason: str) -> None:
        for stage in stages:
            record(stage, StageStatus.SKIPPED, clock(), reason=reason)

    # preprocess
    started = clock()
    try:
        views = preprocess(collected, settings.prompt_fields)
    except Exception as error:
        record(Stage.PREPROCESS, StageStatus.FAILED, started, error=error)
        skip((Stage.SCREEN, Stage.SYNTHESISE), PREPROCESS_FAILED)
        return (), [], [_NOT_PREPARED]
    # An item with no allow-listed field but its identifier has nothing to reason about.
    views = tuple(view for view in views if len(view.fields) > 1)
    record(
        Stage.PREPROCESS,
        StageStatus.SUCCEEDED,
        started,
        counts={"items": len(collected), "prompt_side": len(views)},
    )

    # screen
    started = clock()
    if screener is None:
        record(Stage.SCREEN, StageStatus.FAILED, started, reason=NO_SCREENER)
        skip((Stage.SYNTHESISE,), screening.UNAVAILABLE)
        return (), [], [_NOT_SCREENED]
    screened = screening.screen_items(views, screener)
    if not screened.available:
        record(Stage.SCREEN, StageStatus.FAILED, started, reason=screening.UNAVAILABLE)
        log("screening_unavailable", error_class=screened.error_class, **identity)
        skip((Stage.SYNTHESISE,), screening.UNAVAILABLE)
        return (), [], [_NOT_SCREENED]
    screening.record_decisions(engine, run_id=run_id, attempt=attempt, result=screened, clock=clock)
    for decision in screened.decisions:
        log(
            "screening_decision",
            source=decision.source.value,
            item_id=decision.item_id,
            content_hash=decision.content_hash,
            decision=decision.verdict.decision.value,
            reason=decision.verdict.reason_code,
            screener=decision.verdict.screener,
            screener_version=decision.verdict.version,
            **identity,
        )
    quarantined = [(decision.source, decision.item_id) for decision in screened.quarantined]
    record(
        Stage.SCREEN,
        StageStatus.SUCCEEDED,
        started,
        counts={
            "screened": len(screened.decisions),
            "passed": len(screened.passed),
            "quarantined": len(quarantined),
        },
    )

    # synthesise
    started = clock()
    passed: tuple[Item, ...] = screened.passed
    input_hash = ledger.hash_input([dict(item.fields) for item in passed])
    if not passed:
        record(Stage.SYNTHESISE, StageStatus.SKIPPED, started, reason=synthesis.NO_SCREENED_INPUT)
        return (), quarantined, [synthesis.REASONS[synthesis.NO_SCREENED_INPUT]]
    try:
        if sdk is None:
            raise ModelClientError("no provider client was given")
        client = ModelClient(engine=engine, settings=settings, sdk=sdk(), clock=clock)
    except ModelClientError as error:
        record(
            Stage.SYNTHESISE,
            StageStatus.FAILED,
            started,
            reason=MODEL_NOT_CONFIGURED,
            input_hash=input_hash,
            error=error,
        )
        return (), quarantined, [synthesis.REASONS[synthesis.CALL_FAILED]]
    purchases = next(result for result in results if result.source is Source.PURCHASES)
    result = synthesis.synthesise(
        engine=engine,
        client=client,
        settings=settings,
        run_id=run_id,
        attempt=attempt,
        local_date=local_date,
        items=passed,
        purchases_summary=purchases.details if purchases.available else None,
    )
    record(
        Stage.SYNTHESISE,
        result.status,
        started,
        reason=result.reason_code,
        input_hash=input_hash,
        counts={"given": result.given, "withheld": result.withheld, "notes": len(result.notes)},
    )
    for rejection in result.rejections:
        log(
            "output_rejected",
            rule=rejection.rule,
            where=rejection.where,
            call_id=result.call_id,
            **identity,
        )
    return result.notes, quarantined, [result.reason] if result.reason else []
