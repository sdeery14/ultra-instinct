"""Screening the items of a run, one at a time, and recording what was decided (RFC
section 7.1, ADR-002).

Each preprocessed item is given to the screener on its own. An item passes or is
quarantined. A quarantined item is not passed on; what the briefing says in its place is
decided where the briefing is composed.

**If the screener fails on any item, screening is unavailable and no item passes**, not
even the ones already screened. Nothing unscreened is synthesised (ADR-002), and a run in
which screening half-worked is not one to reason across.

**A decision record holds no item text.** It holds the item's identifier and source, a
hash of what was screened, the screener and its version, the decision and a reason code.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import Engine, insert

from ultra_instinct.screening.screener import Screener, Verdict
from ultra_instinct.sources.records import Item, Source
from ultra_instinct.storage import schema
from ultra_instinct.storage.ledger import hash_input

UNAVAILABLE = "screening_unavailable"

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class ItemDecision:
    """What was decided for one item. No text."""

    item_id: str
    source: Source
    content_hash: str
    verdict: Verdict


@dataclass(frozen=True)
class ScreeningResult:
    """``passed`` holds the items that may go on. When ``available`` is false it is empty,
    there are no decisions, and ``reason_code`` says screening was unavailable."""

    available: bool
    passed: tuple[Item, ...] = ()
    decisions: tuple[ItemDecision, ...] = ()
    reason_code: str | None = None
    error_class: str | None = None

    @property
    def quarantined(self) -> tuple[ItemDecision, ...]:
        return tuple(d for d in self.decisions if not d.verdict.passed)


def screened_text(item: Item) -> str:
    """The text of an item that a screener reads: its text fields, one to a line, in a
    fixed order. The identifier is not content and is left out."""
    return "\n".join(
        value
        for name, value in sorted(item.fields.items())
        if name != "item_id" and isinstance(value, str)
    )


def screen_item(item: Item, screener: Screener) -> ItemDecision:
    """Screen one item. Raises whatever the screener raises."""
    verdict = screener.screen(screened_text(item))
    if not isinstance(verdict, Verdict):
        raise TypeError("a screener returns a Verdict")
    return ItemDecision(
        item_id=item.item_id,
        source=item.source,
        content_hash=hash_input(dict(item.fields)),
        verdict=verdict,
    )


def screen_items(items: Iterable[Item], screener: Screener) -> ScreeningResult:
    """Screen each preprocessed item on its own.

    Give this the prompt-side items that preprocessing returns: what is screened must be
    what would be sent.
    """
    given = tuple(items)
    keys = [(item.source, item.item_id) for item in given]
    if len(set(keys)) != len(keys):
        raise ValueError("two items from one source have the same identifier")
    decisions: list[ItemDecision] = []
    for item in given:
        try:
            decisions.append(screen_item(item, screener))
        except Exception as error:
            # Only the kind of error is kept: its message could repeat the item.
            return ScreeningResult(
                available=False, reason_code=UNAVAILABLE, error_class=type(error).__name__
            )
    passed = tuple(
        item for item, decision in zip(given, decisions, strict=True) if decision.verdict.passed
    )
    return ScreeningResult(available=True, passed=passed, decisions=tuple(decisions))


def record_decisions(
    engine: Engine,
    *,
    run_id: int,
    attempt: int,
    result: ScreeningResult,
    clock: Clock = utc_now,
) -> int:
    """Write a run's decisions in one transaction and return how many were written.

    When screening was unavailable there are none: no decision was made, so none is on
    record, and nothing can be read back as having passed.
    """
    if not result.decisions:
        return 0
    now = clock()
    rows = [
        {
            "run_id": run_id,
            "attempt": attempt,
            "source": decision.source.value,
            "item_id": decision.item_id,
            "content_hash": decision.content_hash,
            "screener": decision.verdict.screener,
            "screener_version": decision.verdict.version,
            "score": decision.verdict.score,
            "threshold": decision.verdict.threshold,
            "decision": decision.verdict.decision.value,
            "reason_code": decision.verdict.reason_code,
            "created_at": now,
        }
        for decision in result.decisions
    ]
    with engine.begin() as connection:
        connection.execute(insert(schema.screening_decisions), rows)
    return len(rows)
