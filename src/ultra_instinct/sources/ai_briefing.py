"""The AI Briefing adapter: reads AI Briefing's export and returns its stories as items.

AI Briefing writes ``latest.json`` into an export directory; this adapter is a consumer
of it (AI Briefing's ADR-006 and ADR-016). It applies AI Briefing's own acceptance rule:
the file is used only if it is present, at most 1 MB, valid against ``daily_briefing.v1``,
dated today in the time zone it states, and not ``empty``. In every other case the source
is unavailable, with a reason. That is not an error.

What the adapter does not do, as a consumer must not:

- read anything but ``latest.json``: not the archive, not AI Briefing's database;
- write to the export directory;
- call AI Briefing, wait for it or retry;
- change a story. Each is carried field for field (ADR-003 decision 5).

The acceptance rule is ported from AI Briefing's ``briefings/acceptance.py``, and the
tests hold it to every case AI Briefing publishes for its consumers.
"""

import json
import os
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ultra_instinct.contracts import contract_validator, load_schema
from ultra_instinct.sources.records import (
    Item,
    ItemKind,
    Reference,
    Source,
    SourceResult,
    unavailable,
)

EXPORT_ENV = "ULTRA_INSTINCT_AI_BRIEFING_EXPORT"
EXPORT_FILE = "latest.json"

RENDER, OMIT = "render", "omit"

ACCEPTED = "accepted"
MISSING = "missing"
TOO_LARGE = "too_large"
NOT_JSON = "not_json"
INVALID = "invalid"
STALE = "stale"
FUTURE = "future"
EMPTY = "empty"
NOT_CONFIGURED = "not_configured"

CONTRACT = "daily_briefing.v1"
# A briefing is a few kilobytes. A consumer refuses a larger file before parsing it.
MAX_BYTES = 1_000_000

# What the reader is told. None of these quotes the file.
REASONS = {
    NOT_CONFIGURED: "AI Briefing's export directory is not configured.",
    MISSING: "AI Briefing has not written a briefing.",
    TOO_LARGE: "AI Briefing's file is too large to be a briefing.",
    NOT_JSON: "AI Briefing's file could not be read; it may have been cut off.",
    INVALID: "AI Briefing's file does not follow its contract.",
    STALE: "AI Briefing has no briefing for today; its latest is from an earlier day.",
    FUTURE: "AI Briefing's file is dated after today.",
    EMPTY: "AI Briefing found nothing to report today.",
}


@dataclass(frozen=True)
class Acceptance:
    """What a consumer does with an export file, and why."""

    outcome: str
    reason: str
    detail: str

    @property
    def render(self) -> bool:
        return self.outcome == RENDER


def _omit(reason: str, detail: str) -> Acceptance:
    return Acceptance(OMIT, reason, detail)


def _judge(data: bytes | None, now: datetime) -> tuple[Acceptance, dict[str, Any] | None]:
    if data is None:
        return _omit(MISSING, "there is no export file"), None
    if len(data) > MAX_BYTES:
        return _omit(TOO_LARGE, f"the file is larger than {MAX_BYTES} bytes"), None
    try:
        content = json.loads(data.decode("utf-8"))
    except ValueError:  # includes a file that is not UTF-8
        return _omit(NOT_JSON, "the file is not JSON"), None
    except RecursionError:
        return _omit(INVALID, "the file is nested too deeply to be a briefing"), None
    errors = sum(1 for _ in contract_validator(load_schema(CONTRACT)).iter_errors(content))
    if errors:
        # Only the count: an error message can quote the file, which holds source text.
        return _omit(INVALID, f"the file does not follow {CONTRACT} ({errors} error(s))"), None
    try:
        zone = ZoneInfo(content["timezone"])
    except (ZoneInfoNotFoundError, ValueError):
        return _omit(INVALID, "the file names a time zone that does not exist"), None
    day = date.fromisoformat(content["local_date"])
    today = now.astimezone(zone).date()
    if day < today:
        return _omit(STALE, f"the briefing is for {day}, and today is {today}"), None
    if day > today:
        return _omit(FUTURE, f"the briefing is for {day}, and today is {today}"), None
    if content["status"] == "empty":
        return _omit(EMPTY, f"the briefing for {day} is empty"), None
    return Acceptance(RENDER, ACCEPTED, f"{content['status']} briefing for {day}"), content


def accept(data: bytes | None, now: datetime) -> Acceptance:
    """Apply the consumer's rule to the bytes of an export file. ``data`` is ``None`` when
    there is no file; ``now`` is an aware time."""
    return _judge(data, now)[0]


def export_directory() -> Path | None:
    """``ULTRA_INSTINCT_AI_BRIEFING_EXPORT``, or ``None`` when it is not set.

    The directory is a deployment fact, so it comes from the environment and not from
    ``config/``.
    """
    configured = os.environ.get(EXPORT_ENV)
    return Path(configured) if configured else None


def read_export(directory: Path) -> bytes | None:
    """The bytes of ``latest.json``, or ``None`` when there is no file that can be read.

    Reads that one file and nothing else, read-only, and no more than one byte past the
    size limit.
    """
    try:
        with (directory / EXPORT_FILE).open("rb") as file:
            return file.read(MAX_BYTES + 1)
    except OSError:
        return None


def _story(story: dict[str, Any]) -> Item:
    return Item(
        item_id=story["item_id"],
        source=Source.AI_BRIEFING,
        kind=ItemKind.STORY,
        fields=story,
        references=tuple(Reference(e["title"], e["url"]) for e in story["evidence"]),
    )


def _watch_item(entry: dict[str, Any]) -> Item:
    return Item(
        item_id=entry["item_id"],
        source=Source.AI_BRIEFING,
        kind=ItemKind.WATCH_ITEM,
        fields=entry,
        references=(Reference(entry["headline"], entry["url"]),),
    )


def collect(directory: Path | None, now: datetime) -> SourceResult:
    """Today's AI Briefing as items, or the source as unavailable with a reason.

    Available: the stories and then the watch list, each in AI Briefing's order, and in
    ``details`` the briefing's own identifier, status, reasons and concept note.
    """
    if directory is None:
        return unavailable(Source.AI_BRIEFING, NOT_CONFIGURED, REASONS[NOT_CONFIGURED])
    verdict, content = _judge(read_export(directory), now)
    if content is None:
        return unavailable(Source.AI_BRIEFING, verdict.reason, REASONS[verdict.reason])
    details: dict[str, Any] = {
        "briefing_id": content["briefing_id"],
        "briefing_status": content["status"],
        "degraded_reasons": tuple(content["degraded_reasons"]),
    }
    if "concept_note" in content:
        details["concept_note"] = content["concept_note"]
    try:
        items = [_story(story) for story in content["stories"]]
        items += [_watch_item(entry) for entry in content["watchlist"]]
        return SourceResult(Source.AI_BRIEFING, available=True, items=tuple(items), details=details)
    except ValueError:
        # Valid against the schema, yet not usable as records: two items share an
        # identifier, which the schema cannot express.
        return unavailable(Source.AI_BRIEFING, INVALID, REASONS[INVALID])
