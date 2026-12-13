"""The calendar adapter uses a snapshot only when it is valid and was generated today,
returns the events of today and the next two days, and reads one file (ADR-004).

The snapshots under ``tests/contracts/calendar_snapshot_v1/`` are the synthetic fixtures
of the contract. Offline, with the time passed in.
"""

import io
import json
import os
import socket
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from ultra_instinct.contracts import load_schema
from ultra_instinct.sources import calendar_snapshot as calendar
from ultra_instinct.sources.records import ItemKind, Source, SourceResult

EXAMPLES = Path(__file__).resolve().parents[1] / "contracts" / "calendar_snapshot_v1"
MANIFEST: dict[str, Any] = json.loads((EXAMPLES / "manifest.json").read_text(encoding="utf-8"))
NEW_YORK = ZoneInfo("America/New_York")
TODAY = date(2026, 12, 14)


def moment(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


# Half an hour after the fixtures were "generated", on the morning of 14 December.
NOW = moment("2026-12-14T11:30:00Z")


def example(file: str = "valid/typical.json") -> dict[str, Any]:
    document: dict[str, Any] = json.loads((EXAMPLES / file).read_text(encoding="utf-8"))
    return document


def directory_with(tmp_path: Path, data: bytes | None) -> Path:
    directory = tmp_path / "snapshot"
    directory.mkdir(exist_ok=True)
    if data is not None:
        (directory / calendar.SNAPSHOT_FILE).write_bytes(data)
    return directory


def collected(tmp_path: Path, document: Any, now: datetime = NOW) -> SourceResult:
    data = json.dumps(document).encode("utf-8")
    return calendar.collect(directory_with(tmp_path, data), now)


def timed(event_id: str, start: str, end: str, title: str = "An example event") -> dict[str, Any]:
    return {
        "event_id": event_id,
        "title": title,
        "start": start,
        "end": end,
        "all_day": False,
        "calendar_label": "Personal",
    }


def all_day(event_id: str, start: str, end: str) -> dict[str, Any]:
    return timed(event_id, start, end) | {"all_day": True}


def snapshot_of(*events: dict[str, Any], **changes: Any) -> dict[str, Any]:
    return example() | {"events": list(events)} | changes


def ids(result: SourceResult) -> list[str]:
    assert result.available, result.reason_code
    return [item.item_id for item in result.items]


# --- a fresh snapshot -------------------------------------------------------------------------


def test_a_fresh_snapshot_yields_its_events(tmp_path: Path) -> None:
    document = example()
    result = collected(tmp_path, document)
    assert result.source is Source.CALENDAR
    assert result.available
    assert (result.reason_code, result.reason) == (None, None)
    first, second = result.items
    assert (first.item_id, first.source, first.kind) == ("e1", Source.CALENDAR, ItemKind.EVENT)
    assert dict(first.fields) == {
        "item_id": "e1",
        "title": "Example planning meeting",
        "start": "2026-12-14T15:00:00Z",
        "end": "2026-12-14T16:00:00Z",
        "all_day": False,
        "calendar_label": "Personal",
    }
    assert dict(second.fields) == {
        "item_id": "e2",
        "title": "Example day off",
        "start": "2026-12-15",
        "end": "2026-12-16",
        "all_day": True,
        "calendar_label": "Personal",
    }
    # A calendar event has no link, and the adapter invents none.
    assert first.references == second.references == ()
    assert dict(result.details) == {
        "timezone": "America/New_York",
        "generated_at": "2026-12-14T11:00:00Z",
        "first_date": "2026-12-14",
        "last_date": "2026-12-16",
    }


@pytest.mark.parametrize("entry", MANIFEST["valid"], ids=lambda e: e["file"])
def test_every_valid_example_is_available(tmp_path: Path, entry: dict[str, str]) -> None:
    document = example(entry["file"])
    result = collected(tmp_path, document)
    assert result.available
    # Every example event falls on 14 to 16 December, so every one is kept.
    assert sorted(ids(result)) == sorted(e["event_id"] for e in document["events"])


def test_a_day_with_no_events_is_available_and_empty(tmp_path: Path) -> None:
    result = collected(tmp_path, example("valid/no_events.json"))
    assert (result.available, result.items) == (True, ())


def test_an_events_fields_are_those_of_the_briefing_contract(tmp_path: Path) -> None:
    contract = load_schema("integrated_briefing.v1")["$defs"]["calendar_event"]
    for item in collected(tmp_path, example("valid/at_limits.json")).items:
        assert set(item.fields) == set(contract["properties"]) == set(contract["required"])


def test_a_title_that_looks_like_markup_or_instructions_is_carried_unchanged(
    tmp_path: Path,
) -> None:
    document = example("valid/text_with_markup.json")
    result = collected(tmp_path, document)
    by_id = {e["event_id"]: e["title"] for e in document["events"]}
    assert {i.item_id: i.fields["title"] for i in result.items} == by_id
    assert "<" in json.dumps(by_id)


def test_events_are_returned_in_start_order(tmp_path: Path) -> None:
    document = snapshot_of(
        timed("late", "2026-12-14T22:00:00Z", "2026-12-14T23:00:00Z"),
        all_day("tomorrow", "2026-12-15", "2026-12-16"),
        timed("early", "2026-12-14T13:00:00Z", "2026-12-14T14:00:00Z"),
        all_day("today", "2026-12-14", "2026-12-15"),
        timed("same-a", "2026-12-14T18:00:00Z", "2026-12-14T19:00:00Z"),
        timed("same-b", "2026-12-14T18:00:00Z", "2026-12-14T18:30:00Z"),
    )
    # An all-day event starts when its day does. Equal starts keep the file's order.
    assert ids(collected(tmp_path, document)) == [
        "today",
        "early",
        "same-a",
        "same-b",
        "late",
        "tomorrow",
    ]


# --- unavailable ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("now", "reason"),
    [
        ("2026-12-14T11:00:00Z", None),  # the moment it was written
        ("2026-12-14T11:30:00Z", None),
        ("2026-12-15T04:59:59Z", None),  # 23:59:59 the same evening in New York
        ("2026-12-15T05:00:00Z", "stale"),  # local midnight
        ("2026-12-15T11:30:00Z", "stale"),  # the next morning: nothing was written today
        ("2026-12-21T11:30:00Z", "stale"),
        ("2026-12-14T04:59:59Z", "future"),  # still 13 December in New York
        ("2026-12-13T11:30:00Z", "future"),
        ("2026-12-15T12:00:00+09:00", None),  # the caller's own zone does not matter
    ],
)
def test_a_snapshot_is_used_only_if_it_was_generated_today_in_its_own_time_zone(
    tmp_path: Path, now: str, reason: str | None
) -> None:
    result = collected(tmp_path, example(), moment(now))
    assert result.reason_code == reason
    assert result.available == (reason is None)


def test_today_is_judged_in_the_snapshots_time_zone_not_in_utc(tmp_path: Path) -> None:
    # Written at 20:00 on 14 December in New York, which is 01:00 UTC on the 15th.
    document = example() | {"generated_at": "2026-12-15T01:00:00Z"}
    assert collected(tmp_path, document, moment("2026-12-15T02:00:00Z")).available
    # The same file in Tokyo was written on the morning of the 15th.
    tokyo = document | {"timezone": "Asia/Tokyo", "window_start": "2026-12-15"}
    assert collected(tmp_path, tokyo, moment("2026-12-15T02:00:00Z")).available
    assert collected(tmp_path, tokyo, moment("2026-12-14T14:00:00Z")).reason_code == "future"


def test_a_missing_snapshot_is_unavailable_not_an_error(tmp_path: Path) -> None:
    for directory in (tmp_path / "does-not-exist", directory_with(tmp_path, None)):
        result = calendar.collect(directory, NOW)
        assert (result.available, result.reason_code) == (False, "missing")
        assert result.items == ()


def test_an_unconfigured_directory_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(calendar.SNAPSHOT_ENV, raising=False)
    assert calendar.snapshot_directory() is None
    result = calendar.collect(calendar.snapshot_directory(), NOW)
    assert (result.available, result.reason_code) == (False, "not_configured")
    monkeypatch.setenv(calendar.SNAPSHOT_ENV, str(tmp_path))
    assert calendar.snapshot_directory() == tmp_path


@pytest.mark.parametrize("entry", MANIFEST["invalid"], ids=lambda e: e["file"])
def test_every_invalid_example_is_unavailable(tmp_path: Path, entry: dict[str, str]) -> None:
    result = collected(tmp_path, example(entry["file"]))
    assert (result.available, result.reason_code) == (False, "invalid"), entry["shows"]


def test_a_truncated_snapshot_is_unavailable(tmp_path: Path) -> None:
    whole = (EXAMPLES / "valid" / "typical.json").read_bytes()
    for size in (0, 1, len(whole) // 3, len(whole) // 2, len(whole) - 2):
        result = calendar.collect(directory_with(tmp_path, whole[:size]), NOW)
        assert (result.available, result.reason_code) == (False, "not_json"), size


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"\xff\xfe{}", "not_json"),
        (b"[" * 100_000 + b"]" * 100_000, "invalid"),
        (b" " * (calendar.MAX_BYTES + 1), "too_large"),
        (b" " * calendar.MAX_BYTES, "not_json"),
        (b"[]", "invalid"),
        (b"null", "invalid"),
    ],
    ids=["not utf-8", "nested too deeply", "too large", "at the limit", "a list", "null"],
)
def test_a_file_that_is_not_a_snapshot_is_unavailable(
    tmp_path: Path, data: bytes, reason: str
) -> None:
    assert calendar.collect(directory_with(tmp_path, data), NOW).reason_code == reason


def test_the_largest_valid_snapshot_is_well_under_the_size_limit() -> None:
    assert (EXAMPLES / "valid" / "at_limits.json").stat().st_size < calendar.MAX_BYTES // 10


def test_no_more_than_one_byte_past_the_limit_is_read(tmp_path: Path) -> None:
    data = calendar.read_snapshot(directory_with(tmp_path, b" " * (calendar.MAX_BYTES * 3)))
    assert data is not None
    assert len(data) == calendar.MAX_BYTES + 1


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"timezone": "Mars/Olympus_Mons"}, "invalid"),
        # A window that ends before it starts.
        ({"window_start": "2026-12-16", "window_end": "2026-12-14"}, "invalid"),
        # Written today, but about other days: it says nothing about today.
        ({"window_start": "2026-12-15", "window_end": "2026-12-17"}, "wrong_window"),
        ({"window_start": "2026-12-10", "window_end": "2026-12-13"}, "wrong_window"),
    ],
)
def test_a_snapshot_that_cannot_describe_today_is_unavailable(
    tmp_path: Path, changes: dict[str, str], reason: str
) -> None:
    result = collected(tmp_path, example() | changes)
    assert (result.available, result.reason_code) == (False, reason)


@pytest.mark.parametrize(
    "event",
    [
        timed("e9", "2026-12-14T16:00:00Z", "2026-12-14T15:00:00Z"),
        all_day("e9", "2026-12-15", "2026-12-14"),
    ],
    ids=["timed", "all day"],
)
def test_an_event_that_ends_before_it_starts_makes_the_snapshot_unusable(
    tmp_path: Path, event: dict[str, Any]
) -> None:
    result = collected(tmp_path, snapshot_of(example()["events"][0], event))
    assert (result.available, result.reason_code) == (False, "invalid")


def test_two_events_sharing_an_identifier_make_the_snapshot_unusable(tmp_path: Path) -> None:
    event = example()["events"][0]
    result = collected(tmp_path, snapshot_of(event, event | {"title": "Another"}))
    assert (result.available, result.reason_code) == (False, "invalid")


def test_every_reason_has_words_for_the_reader_that_quote_nothing(tmp_path: Path) -> None:
    assert set(calendar.REASONS) == {
        "not_configured",
        "missing",
        "too_large",
        "not_json",
        "invalid",
        "stale",
        "future",
        "wrong_window",
    }
    for words in calendar.REASONS.values():
        assert words.endswith(".")
        assert len(words) <= 200  # the contract's limit for an unavailable reason
    marker = "Title-From-An-Invitation-9c1e"
    document = example()
    document["events"][0]["title"] = marker
    document["events"][0]["description"] = marker
    result = collected(tmp_path, document)
    assert result.reason_code == "invalid"
    assert marker not in str(result.reason)


# --- which local dates an event falls on ------------------------------------------------------


def days(*numbers: int) -> tuple[date, ...]:
    return tuple(date(2026, 12, n) for n in numbers)


@pytest.mark.parametrize(
    ("event", "expected"),
    [
        # All-day: `end` is the day after the last day.
        (all_day("e", "2026-12-14", "2026-12-15"), days(14)),
        (all_day("e", "2026-12-14", "2026-12-17"), days(14, 15, 16)),
        (all_day("e", "2026-12-14", "2026-12-14"), days(14)),
        # Timed, in New York (UTC-5 in December).
        (timed("e", "2026-12-14T15:00:00Z", "2026-12-14T16:00:00Z"), days(14)),
        # 20:00 to 21:00 local: two UTC dates, one local date.
        (timed("e", "2026-12-15T01:00:00Z", "2026-12-15T02:00:00Z"), days(14)),
        # 23:00 to 01:30 local: across local midnight.
        (timed("e", "2026-12-15T04:00:00Z", "2026-12-15T06:30:00Z"), days(14, 15)),
        # 22:00 to midnight local: it ends as the 15th begins, and is not on the 15th.
        (timed("e", "2026-12-15T03:00:00Z", "2026-12-15T05:00:00Z"), days(14)),
        # Midnight to 01:00 local on the 15th: not on the 14th.
        (timed("e", "2026-12-15T05:00:00Z", "2026-12-15T06:00:00Z"), days(15)),
        # 23:59 UTC on the 14th is 18:59 local on the 14th.
        (timed("e", "2026-12-14T23:59:00Z", "2026-12-15T00:01:00Z"), days(14)),
        # Several days.
        (timed("e", "2026-12-14T14:00:00Z", "2026-12-17T22:00:00Z"), days(14, 15, 16, 17)),
        # A reminder with no length, at 09:00 and exactly at local midnight.
        (timed("e", "2026-12-14T14:00:00Z", "2026-12-14T14:00:00Z"), days(14)),
        (timed("e", "2026-12-15T05:00:00Z", "2026-12-15T05:00:00Z"), days(15)),
    ],
)
def test_an_event_falls_on_the_right_local_dates(
    event: dict[str, Any], expected: tuple[date, ...]
) -> None:
    # Every date from the first to the last, as the cases list them.
    assert calendar.local_span(event, NEW_YORK) == (expected[0], expected[-1])
    assert len(expected) == (expected[-1] - expected[0]).days + 1


def test_the_local_dates_depend_on_the_time_zone() -> None:
    event = timed("e", "2026-12-14T23:00:00Z", "2026-12-15T01:00:00Z")
    assert calendar.local_span(event, NEW_YORK) == (TODAY, TODAY)  # 18:00 to 20:00
    assert calendar.local_span(event, ZoneInfo("UTC")) == (TODAY, date(2026, 12, 15))
    tokyo = calendar.local_span(event, ZoneInfo("Asia/Tokyo"))  # 08:00 to 10:00
    assert tokyo == (date(2026, 12, 15), date(2026, 12, 15))


def test_local_dates_are_right_on_the_days_the_clocks_change() -> None:
    # Clocks go forward at 02:00 on 14 March 2027: local midnight moves from 05:00 to
    # 04:00 UTC. An event from 04:30 to 05:30 UTC on the 15th is 00:30 to 01:30 local.
    event = timed("e", "2027-03-15T04:30:00Z", "2027-03-15T05:30:00Z")
    assert calendar.local_span(event, NEW_YORK) == (date(2027, 3, 15), date(2027, 3, 15))
    # The day before the change, the same UTC times are 23:30 to 00:30 local.
    event = timed("e", "2027-03-14T04:30:00Z", "2027-03-14T05:30:00Z")
    assert calendar.local_span(event, NEW_YORK) == (date(2027, 3, 13), date(2027, 3, 14))
    # Clocks go back on 1 November 2026: that local day is 25 hours long.
    event = timed("e", "2026-11-01T04:00:00Z", "2026-11-02T05:00:00Z")
    assert calendar.local_span(event, NEW_YORK) == (date(2026, 11, 1), date(2026, 11, 1))


# --- today and the next two days --------------------------------------------------------------


def test_only_events_of_today_and_the_next_two_days_are_kept(tmp_path: Path) -> None:
    document = snapshot_of(
        all_day("yesterday", "2026-12-13", "2026-12-14"),
        timed("ended-at-midnight", "2026-12-14T03:00:00Z", "2026-12-14T05:00:00Z"),
        timed("overnight-into-today", "2026-12-14T03:00:00Z", "2026-12-14T06:00:00Z"),
        all_day("ongoing", "2026-12-10", "2026-12-20"),
        timed("today", "2026-12-14T15:00:00Z", "2026-12-14T16:00:00Z"),
        all_day("tomorrow", "2026-12-15", "2026-12-16"),
        timed("day-after-late", "2026-12-17T03:00:00Z", "2026-12-17T04:59:00Z"),
        timed("starts-on-the-last-day", "2026-12-17T04:00:00Z", "2026-12-17T08:00:00Z"),
        timed("three-days-out", "2026-12-17T05:00:00Z", "2026-12-17T06:00:00Z"),
        all_day("three-days-out-all-day", "2026-12-17", "2026-12-18"),
        window_end="2026-12-20",
    )
    result = collected(tmp_path, document)
    assert ids(result) == [
        "ongoing",
        "overnight-into-today",
        "today",
        "tomorrow",
        "day-after-late",
        "starts-on-the-last-day",
    ]
    assert (result.details["first_date"], result.details["last_date"]) == (
        "2026-12-14",
        "2026-12-16",
    )


def test_a_snapshot_that_stops_sooner_says_how_far_it_reaches(tmp_path: Path) -> None:
    result = collected(tmp_path, example() | {"window_end": "2026-12-14"})
    assert result.available
    assert (result.details["first_date"], result.details["last_date"]) == (
        "2026-12-14",
        "2026-12-14",
    )


def test_the_three_days_are_counted_from_today_not_from_the_window(tmp_path: Path) -> None:
    # A window that began last week: today is still 14 December.
    document = snapshot_of(
        all_day("last-week", "2026-12-08", "2026-12-09"),
        all_day("today", "2026-12-14", "2026-12-15"),
        window_start="2026-12-07",
    )
    assert ids(collected(tmp_path, document)) == ["today"]


def test_an_event_of_any_length_costs_no_more_than_a_short_one(tmp_path: Path) -> None:
    # The contract bounds how many events there are, not how long one lasts. Two hundred
    # that span every date there is are judged by their two ends, not day by day.
    forever = [all_day(f"a{n}", "0001-01-01", "9999-12-31") for n in range(100)]
    forever += [timed(f"t{n}", "0002-01-01T00:00:00Z", "9998-12-31T00:00:00Z") for n in range(100)]
    started = time.perf_counter()
    result = collected(tmp_path, snapshot_of(*forever))
    elapsed = time.perf_counter() - started
    assert len(ids(result)) == 200
    # Day by day this took minutes; by its ends it takes a fraction of a second.
    assert elapsed < 5
    assert calendar.local_span(forever[0], NEW_YORK) == (date(1, 1, 1), date(9999, 12, 30))


@pytest.mark.parametrize("zone", ["America/New_York", "Asia/Tokyo", "UTC"])
def test_an_all_day_event_from_the_first_date_there_is_can_be_sorted(
    tmp_path: Path, zone: str
) -> None:
    document = snapshot_of(
        timed("today", "2026-12-14T15:00:00Z", "2026-12-14T16:00:00Z"),
        all_day("always", "0001-01-01", "9999-12-31"),
        timezone=zone,
    )
    assert ids(collected(tmp_path, document)) == ["always", "today"]


@pytest.mark.parametrize(
    ("zone", "start", "end"),
    [
        # Midnight UTC on the first day of year 1 is the evening before in New York.
        ("America/New_York", "0001-01-01T00:00:00Z", "2026-12-14T16:00:00Z"),
        # The last evening of year 9999 UTC is the next morning in Tokyo.
        ("Asia/Tokyo", "2026-12-14T15:00:00Z", "9999-12-31T23:00:00Z"),
    ],
)
def test_a_time_with_no_local_date_makes_the_snapshot_unusable(
    tmp_path: Path, zone: str, start: str, end: str
) -> None:
    document = snapshot_of(timed("edge", start, end), timezone=zone)
    result = collected(tmp_path, document)
    assert (result.available, result.reason_code) == (False, "invalid")


@pytest.mark.parametrize(
    ("zone", "generated_at", "now"),
    [
        # Midnight UTC on the first day of year 1 is the evening before in New York.
        ("America/New_York", "0001-01-01T00:00:00Z", "2026-12-14T11:30:00Z"),
        # Before 1883 New York kept local mean time, a little under five hours behind.
        ("America/New_York", "0001-01-01T04:00:00Z", "0001-01-01T12:00:00Z"),
        # The last evening of year 9999 UTC is the next morning in Tokyo.
        ("Asia/Tokyo", "9999-12-31T23:00:00Z", "2026-12-14T11:30:00Z"),
        ("Asia/Tokyo", "9999-12-31T15:00:00Z", "9999-12-31T14:00:00Z"),
    ],
)
def test_a_generation_time_with_no_local_date_is_unavailable_not_an_error(
    tmp_path: Path, zone: str, generated_at: str, now: str
) -> None:
    document = example() | {"timezone": zone, "generated_at": generated_at}
    result = collected(tmp_path, document, moment(now))
    assert (result.available, result.reason_code) == (False, "invalid")


@pytest.mark.parametrize(
    ("generated_at", "now", "reason"),
    [
        # The earliest and latest times that do have a local date are judged as any other.
        ("0001-01-01T05:00:00Z", "2026-12-14T11:30:00Z", "stale"),
        ("9999-12-31T23:59:59Z", "2026-12-14T11:30:00Z", "future"),
    ],
)
def test_a_generation_time_at_the_edge_that_has_a_local_date_is_judged_normally(
    tmp_path: Path, generated_at: str, now: str, reason: str
) -> None:
    result = collected(tmp_path, example() | {"generated_at": generated_at}, moment(now))
    assert (result.available, result.reason_code) == (False, reason)


def test_a_snapshot_dated_the_last_day_there_is_does_not_raise(tmp_path: Path) -> None:
    # Today plus two days would be past the last date there is.
    document = example() | {
        "generated_at": "9999-12-31T12:00:00Z",
        "window_start": "9999-12-31",
        "window_end": "9999-12-31",
        "events": [],
    }
    result = collected(tmp_path, document, moment("9999-12-31T13:00:00Z"))
    assert (result.available, result.reason_code) == (False, "invalid")


# --- one file, read-only, and no network ------------------------------------------------------


def snapshot(directory: Path) -> dict[str, tuple[int, int, bytes]]:
    return {
        path.relative_to(directory).as_posix(): (
            path.stat().st_mtime_ns,
            path.stat().st_size,
            path.read_bytes(),
        )
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def test_the_adapter_reads_only_latest_json_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = directory_with(tmp_path, (EXAMPLES / "valid" / "typical.json").read_bytes())
    (directory / "previous.json").write_bytes(b"not for the adapter")
    before = snapshot(directory)
    opened: list[tuple[Path, str]] = []
    real = io.open

    def spy(file: Any, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        if not isinstance(file, int):
            opened.append((Path(os.fspath(file)), mode))
        return real(file, mode, *args, **kwargs)

    monkeypatch.setattr(io, "open", spy)
    result = calendar.collect(directory, NOW)
    monkeypatch.undo()

    assert result.available
    inside = [(path, mode) for path, mode in opened if path.is_relative_to(directory)]
    assert inside == [(directory / "latest.json", "rb")]
    assert snapshot(directory) == before


@pytest.mark.parametrize("data", [None, b"", b"{"], ids=["missing", "empty file", "cut off"])
def test_nothing_is_written_when_the_snapshot_is_unavailable(
    tmp_path: Path, data: bytes | None
) -> None:
    directory = directory_with(tmp_path, data)
    before = snapshot(directory)
    assert not calendar.collect(directory, NOW).available
    assert snapshot(directory) == before


def test_the_adapter_makes_no_network_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the calendar adapter opened a socket")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    assert collected(tmp_path, example()).available
    assert not calendar.collect(tmp_path / "nowhere", NOW).available
    assert not collected(tmp_path, example(), moment("2026-12-20T11:30:00Z")).available


def test_the_adapter_has_no_way_to_reach_a_network_or_hold_a_credential() -> None:
    source = Path(calendar.__file__).read_text(encoding="utf-8")
    imported = {
        line.split()[1].split(".")[0]
        for line in source.splitlines()
        if line.startswith(("import ", "from "))
    }
    assert imported == {"json", "os", "datetime", "pathlib", "typing", "zoneinfo", "ultra_instinct"}
    # The only thing it takes from the environment is the directory.
    assert source.count("os.environ") == 1
