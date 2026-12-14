"""The synthesis stage: one model call that writes the cross-domain notes, or a stated
reason why there are none (RFC section 5.3, ADR-002, ADR-005).

In order:

1. **The switch.** When ``real_data.screen_and_synthesise`` is off in ``config/``, the
   stage does nothing at all: it reads no record and makes no call.
2. **Only screened items.** An item is placed in the prompt only if this run's attempt
   has a recorded decision that passed it, and the decision is for exactly these fields
   (their hash is compared). An item that was quarantined, never screened, screened in
   another run, or changed since screening is left out. So is an item with a field
   outside the allow-list's shape, and so are two items that share an identifier, since a
   note citing it could mean either.
3. **The prompt.** The system text is the fixed one in ``ultra_instinct.prompts``. The
   user message is one JSON document: the date, and each item's allow-listed fields under
   its source. This module reads nothing from the environment and no file but the output
   schema, so a credential cannot reach a prompt from here.
4. **The call**, through the model client, which checks the budget and records the call.
5. **The rules.** The output is used only if ``ultra_instinct.validation.output`` accepts
   all of it. One rejected note rejects every note.

Whatever goes wrong, the stage returns a result and raises nothing: the briefing still
goes out with its deterministic sections and the reason given here. A reason is a fixed
sentence. It never quotes an item or the model.

The stage does not write to the run ledger. The run records the stage from the result.
"""

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import Engine, select

from ultra_instinct.contracts import load_schema
from ultra_instinct.model.client import ModelClient
from ultra_instinct.prompts import synthesis as prompt
from ultra_instinct.settings import Settings
from ultra_instinct.sources.records import Item, Source
from ultra_instinct.storage import database, schema
from ultra_instinct.storage.ledger import hash_input
from ultra_instinct.storage.schema import CallPurpose, CallStatus, ScreeningDecision, StageStatus
from ultra_instinct.validation.output import SCHEMA_NAME, Rejection, check_output

# Why there are no notes.
REAL_DATA_OFF = "real_data_off"
NO_SCREENED_INPUT = "no_screened_input"
BUDGET_REFUSED = "budget_refused"
MODEL_DECLINED = "model_declined"
CALL_FAILED = "call_failed"
INVALID_OUTPUT = "invalid_output"

# What the reader is told. ``real_data_off`` has no sentence: synthesis being switched
# off is a setting, not something that went wrong with the day's briefing.
REASONS: Mapping[str, str] = {
    NO_SCREENED_INPUT: "Cross-domain notes were skipped: no item passed screening.",
    BUDGET_REFUSED: "Cross-domain notes were skipped: the model budget would have been passed.",
    MODEL_DECLINED: "Cross-domain notes were skipped: the model declined to write them.",
    CALL_FAILED: "Cross-domain notes were skipped: the model call failed.",
    INVALID_OUTPUT: "Cross-domain notes were left out: the model's output did not pass the checks.",
}

# The provider's structured output takes a subset of JSON Schema. These keywords are
# taken out of the schema that is sent. The answer is still held to all of them: the
# rules check it against the contract schema itself.
_NOT_SENT = frozenset(
    {
        "$schema",
        "$id",
        "title",
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
        "uniqueItems",
        "pattern",
    }
)
_CURRENCY_LENGTH = 3
_KEY_LIMIT = 32


@dataclass(frozen=True)
class SynthesisResult:
    """What came of the stage. ``notes`` are ready to place in a briefing: each has a
    ``note_id``, a ``kind``, a ``text`` and its ``cites``.

    ``reason_code`` says why there are no notes, and ``reason`` is the sentence for the
    reader when there is one. A call that succeeded with nothing worth saying has neither.
    """

    status: StageStatus
    notes: tuple[Mapping[str, Any], ...] = ()
    reason_code: str | None = None
    given: int = 0  # items placed in the prompt
    withheld: int = 0  # items offered and left out
    call_id: int | None = None
    # Which rules the output broke, and where. No text.
    rejections: tuple[Rejection, ...] = ()

    @property
    def reason(self) -> str | None:
        return REASONS.get(self.reason_code) if self.reason_code else None


def request_schema(contract: Any) -> Any:
    """The contract schema as it is sent: without the keywords the provider's structured
    output does not take."""
    if isinstance(contract, Mapping):
        return {
            key: request_schema(value) for key, value in contract.items() if key not in _NOT_SENT
        }
    if isinstance(contract, list):
        return [request_schema(value) for value in contract]
    return contract


def _plain_key(key: object) -> bool:
    return (
        isinstance(key, str)
        and 0 < len(key) <= _KEY_LIMIT
        and key.isascii()
        and (key.replace("_", "").isalpha() and key.islower())
    )


def _is_code(value: object) -> bool:
    """A currency code: the only text allowed inside a nested value."""
    return (
        isinstance(value, str)
        and len(value) == _CURRENCY_LENGTH
        and value.isascii()
        and value.isalpha()
        and value.isupper()
    )


def _figures(value: object) -> bool:
    """An amount: whole numbers and a currency code, under plain names. A screener reads
    an item's own text fields and nothing nested, so nested text is held to this."""
    return isinstance(value, Mapping) and all(
        _plain_key(key) and (isinstance(inner, bool | int) or _is_code(inner))
        for key, inner in value.items()
    )


def _sendable(fields: Mapping[str, Any]) -> bool:
    return all(isinstance(value, bool | int | str) or _figures(value) for value in fields.values())


def _passed(engine: Engine, run_id: int, attempt: int) -> dict[tuple[str, str], str]:
    """The items this attempt's screening passed, each with the hash of what was screened."""
    decisions = schema.screening_decisions
    with database.reading(engine) as connection:
        rows = connection.execute(
            select(decisions.c.source, decisions.c.item_id, decisions.c.content_hash).where(
                decisions.c.run_id == run_id,
                decisions.c.attempt == attempt,
                decisions.c.decision == ScreeningDecision.PASS.value,
            )
        ).all()
    return {(row.source, row.item_id): row.content_hash for row in rows}


def _document(
    local_date: date,
    timezone: str,
    given: Iterable[tuple[Item, Mapping[str, Any]]],
    summary: Mapping[str, Any] | None,
) -> dict[str, Any]:
    items: dict[str, list[dict[str, Any]]] = {source.value: [] for source in Source}
    for item, fields in given:
        items[item.source.value].append({"kind": item.kind.value, **fields})
    document: dict[str, Any] = {
        "local_date": local_date.isoformat(),
        "timezone": timezone,
        "items": items,
    }
    if summary:
        document["purchases_summary"] = dict(summary)
    return document


def synthesise(
    *,
    engine: Engine,
    client: ModelClient,
    settings: Settings,
    run_id: int,
    attempt: int,
    local_date: date,
    items: Iterable[Item],
    purchases_summary: Mapping[str, Any] | None = None,
) -> SynthesisResult:
    """Write the day's cross-domain notes from the items screening passed.

    ``items`` are the prompt-side items that preprocessing returned and screening read.
    ``purchases_summary`` is what the purchases source says about the whole; only its
    allow-listed figures are used. Call this outside any database transaction.
    """
    if not settings.real_data.screen_and_synthesise:
        return SynthesisResult(StageStatus.SKIPPED, reason_code=REAL_DATA_OFF)

    offered = tuple(items)
    passed = _passed(engine, run_id, attempt)
    times_offered: dict[str, int] = {}
    for item in offered:
        times_offered[item.item_id] = times_offered.get(item.item_id, 0) + 1
    given: list[tuple[Item, dict[str, Any]]] = []
    for item in offered:
        allowed = settings.prompt_fields.for_source(item.source.value)
        if (
            passed.get((item.source.value, item.item_id)) == hash_input(dict(item.fields))
            and times_offered[item.item_id] == 1
            and set(item.fields) <= set(allowed)
            and item.fields.get("item_id") == item.item_id
            and _sendable(item.fields)
        ):
            given.append(
                (item, {name: item.fields[name] for name in allowed if name in item.fields})
            )
    withheld = len(offered) - len(given)
    if not given:
        return SynthesisResult(
            StageStatus.SKIPPED, reason_code=NO_SCREENED_INPUT, withheld=withheld
        )

    summary: dict[str, Any] = {}
    if purchases_summary and any(item.source is Source.PURCHASES for item, _ in given):
        for name in settings.prompt_fields.purchases_summary:
            value = purchases_summary.get(name)
            if isinstance(value, bool | int) or _figures(value):
                summary[name] = value

    user = json.dumps(
        _document(local_date, settings.timezone, given, summary), ensure_ascii=False, indent=1
    )
    result = client.call(
        run_id=run_id,
        attempt=attempt,
        purpose=CallPurpose.SYNTHESIS,
        prompt_version=prompt.VERSION,
        system=prompt.SYSTEM,
        user=user,
        output_schema=request_schema(load_schema(SCHEMA_NAME)),
    )

    def no_notes(reason_code: str, rejections: tuple[Rejection, ...] = ()) -> SynthesisResult:
        return SynthesisResult(
            StageStatus.FAILED,
            reason_code=reason_code,
            given=len(given),
            withheld=withheld,
            call_id=result.call_id,
            rejections=rejections,
        )

    if result.status is CallStatus.BUDGET_REFUSED:
        return no_notes(BUDGET_REFUSED)
    if result.status is CallStatus.REFUSED:
        return no_notes(MODEL_DECLINED)
    if not result.succeeded:
        return no_notes(CALL_FAILED)
    rejections = check_output(result.output, [item.item_id for item, _ in given])
    if rejections:
        return no_notes(INVALID_OUTPUT, rejections)
    notes = tuple(
        {
            "note_id": f"note-{position}",
            "kind": note["kind"],
            "text": note["text"],
            "cites": tuple(note["cites"]),
        }
        for position, note in enumerate(result.output["notes"], start=1)
    )
    return SynthesisResult(
        StageStatus.SUCCEEDED,
        notes=notes,
        given=len(given),
        withheld=withheld,
        call_id=result.call_id,
    )
