"""The calendar adapter: reads the snapshot Home Assistant writes (ADR-004).

Home Assistant writes ``latest.json`` into a snapshot directory before each run; this
adapter reads that one file. Ultra Instinct holds no calendar credential and makes no
request to Google or to Home Assistant.

The snapshot is used only if it is present, at most 1 MB, valid against
``calendar_snapshot.v1``, and was generated today in the time zone it states. In every
other case the source is unavailable, with a reason. That is not an error: the briefing is
degraded and says so. A missing calendar must never look like an empty day.

The adapter returns the events that fall on today or the next two days, in start order.
An event's title is untrusted text, since anyone can send an invitation; it is carried
unchanged here and preprocessed and screened later.
"""

import json
import os
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ultra_instinct.contracts import contract_validator, load_schema
from ultra_instinct.sources.records import Item, ItemKind, Source, SourceResult, unavailable

SNAPSHOT_ENV = "ULTRA_INSTINCT_CALENDAR_SNAPSHOT"
SNAPSHOT_FILE = "latest.json"

NOT_CONFIGURED = "not_configured"
MISSING = "missing"
TOO_LARGE = "too_large"
NOT_JSON = "not_json"
INVALID = "invalid"
STALE = "stale"
FUTURE = "future"
WRONG_WINDOW = "wrong_window"

CONTRACT = "calendar_snapshot.v1"
# The largest valid snapshot, two hundred events, is well under a tenth of this.
MAX_BYTES = 1_000_000
# Today and the next two days.
DAYS = 3

# What the reader is told. None of these quotes the file.
REASONS = {
    NOT_CONFIGURED: "The calendar snapshot directory is not configured.",
    MISSING: "No calendar snapshot has been written.",
    TOO_LARGE: "The calendar snapshot is too large to be one.",
    NOT_JSON: "The calendar snapshot could not be read; it may have been cut off.",
    INVALID: "The calendar snapshot does not follow its contract.",
    STALE: "No calendar snapshot for today; the latest is from an earlier day.",
    FUTURE: "The calendar snapshot is dated after today.",
    WRONG_WINDOW: "The calendar snapshot does not cover today.",
}


def snapshot_directory() -> Path | None:
    """``ULTRA_INSTINCT_CALENDAR_SNAPSHOT``, or ``None`` when it is not set.

    The directory is a deployment fact, so it comes from the environment and not from
    ``config/``.
    """
    configured = os.environ.get(SNAPSHOT_ENV)
    return Path(configured) if configured else None


def read_snapshot(directory: Path) -> bytes | None:
    """The bytes of ``latest.json``, or ``None`` when there is no file that can be read.

    Reads that one file, read-only, and no more than one byte past the size limit.
    """
    try:
        with (directory / SNAPSHOT_FILE).open("rb") as file:
            return file.read(MAX_BYTES + 1)
    except OSError:
        return None


def _instant(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)


def _midnight(day: date, zone: ZoneInfo) -> datetime:
    """The instant a local date begins."""
    return datetime.combine(day, time.min, tzinfo=zone).astimezone(UTC)


def local_span(event: dict[str, Any], zone: ZoneInfo) -> tuple[date, date]:
    """The first and the last local date an event falls on, in the given time zone.

    Only the two ends are worked out, however long the event is: a snapshot may hold an
    event that lasts for centuries.

    An all-day event's ``end`` is the day after its last day. A timed event that ends
    exactly at local midnight does not fall on the day that begins then.

    Raises ``ValueError`` for an event that ends before it starts.
    """
    if event["all_day"]:
        first, end_day = date.fromisoformat(event["start"]), date.fromisoformat(event["end"])
        if end_day < first:
            raise ValueError("an event ends before it starts")
        # An all-day event that starts and ends on one date is taken as that one day.
        last = max(first, end_day - timedelta(days=1))
    else:
        start, end = _instant(event["start"]), _instant(event["end"])
        if end < start:
            raise ValueError("an event ends before it starts")
        first = start.astimezone(zone).date()
        # The last moment the event occupies: just before its end, unless it has no length.
        last_moment = end - timedelta(microseconds=1) if end > start else end
        last = last_moment.astimezone(zone).date()
    return first, last


def _starts_at(event: dict[str, Any], zone: ZoneInfo) -> datetime:
    """When an event starts, as an instant, so that events sort in start order. An
    all-day event starts when its first local date does."""
    if event["all_day"]:
        try:
            return _midnight(date.fromisoformat(event["start"]), zone)
        except OverflowError:  # the first day of year 1, east of Greenwich
            return datetime.min.replace(tzinfo=UTC)
    return _instant(event["start"])


def _item(event: dict[str, Any]) -> Item:
    # The fields of an event in the integrated briefing, and nothing else. The snapshot
    # has nothing else: the contract is closed.
    return Item(
        item_id=event["event_id"],
        source=Source.CALENDAR,
        kind=ItemKind.EVENT,
        fields={
            "item_id": event["event_id"],
            "title": event["title"],
            "start": event["start"],
            "end": event["end"],
            "all_day": event["all_day"],
            "calendar_label": event["calendar_label"],
        },
    )


def _collect(data: bytes | None, now: datetime) -> SourceResult:
    def no(reason_code: str) -> SourceResult:
        return unavailable(Source.CALENDAR, reason_code, REASONS[reason_code])

    if data is None:
        return no(MISSING)
    if len(data) > MAX_BYTES:
        return no(TOO_LARGE)
    try:
        content = json.loads(data.decode("utf-8"))
    except ValueError:  # includes a file that is not UTF-8
        return no(NOT_JSON)
    except RecursionError:
        return no(INVALID)
    if next(contract_validator(load_schema(CONTRACT)).iter_errors(content), None) is not None:
        return no(INVALID)
    try:
        return _from_valid(content, now)
    except _UnusableError as stopped:
        return no(stopped.reason_code)
    except (ValueError, OverflowError):
        # Valid against the schema, yet not usable: an event that ends before it starts,
        # two events with one identifier, or a time at the very edge of the calendar that
        # has no local date in the snapshot's zone (its own `generated_at` included). The
        # schema cannot express any of these.
        return no(INVALID)


class _UnusableError(Exception):
    """Carries a reason code out of `_from_valid`. Never leaves this module."""

    def __init__(self, reason_code: str) -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code


def _from_valid(content: dict[str, Any], now: datetime) -> SourceResult:
    """The result for a snapshot that is valid against the schema. Raises `_UnusableError`
    with a reason, or `ValueError` or `OverflowError` for one that cannot be used."""
    try:
        zone = ZoneInfo(content["timezone"])
    except ZoneInfoNotFoundError:
        raise _UnusableError(INVALID) from None
    # "Today" is today where the snapshot says it was written for.
    today = now.astimezone(zone).date()
    generated = _instant(content["generated_at"]).astimezone(zone).date()
    if generated < today:
        raise _UnusableError(STALE)
    if generated > today:
        raise _UnusableError(FUTURE)
    first_covered = date.fromisoformat(content["window_start"])
    last_covered = date.fromisoformat(content["window_end"])
    if last_covered < first_covered:
        raise _UnusableError(INVALID)
    if not first_covered <= today <= last_covered:
        raise _UnusableError(WRONG_WINDOW)
    last_wanted = today + timedelta(days=DAYS - 1)

    def wanted(event: dict[str, Any]) -> bool:
        first, last = local_span(event, zone)
        return first <= last_wanted and last >= today

    events = [event for event in content["events"] if wanted(event)]
    events.sort(key=lambda e: _starts_at(e, zone))  # stable: ties keep the file's order
    return SourceResult(
        Source.CALENDAR,
        available=True,
        items=tuple(_item(event) for event in events),
        details={
            "timezone": content["timezone"],
            "generated_at": content["generated_at"],
            "first_date": today.isoformat(),
            "last_date": min(last_wanted, last_covered).isoformat(),
        },
    )


def collect(directory: Path | None, now: datetime) -> SourceResult:
    """The events of today and the next two days as items, or the source as unavailable.

    ``now`` is an aware time. Available: the events in start order, and in ``details`` the
    snapshot's time zone, when it was generated, and the first and last local dates the
    items cover (the last is earlier than two days ahead when the snapshot stops sooner).
    """
    if directory is None:
        return unavailable(Source.CALENDAR, NOT_CONFIGURED, REASONS[NOT_CONFIGURED])
    return _collect(read_snapshot(directory), now)
