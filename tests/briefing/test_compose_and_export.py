"""Composing ``integrated_briefing.v1`` and exporting it (ADR-003 decisions 2, 3 and 5;
ADR-002).

The source results are made by the real adapters from the synthetic example files under
``tests/``. Every composed document is checked against the contract.
"""

import json
import os
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from ultra_instinct.briefing import compose as composing
from ultra_instinct.briefing import export as exporting
from ultra_instinct.briefing.compose import ComposeError, compose
from ultra_instinct.briefing.export import ExportError, export
from ultra_instinct.sources import ai_briefing, calendar_snapshot, projectbudget
from ultra_instinct.sources.records import (
    Item,
    ItemKind,
    Reference,
    Source,
    SourceResult,
    unavailable,
)

TESTS = Path(__file__).resolve().parents[1]
STORIES_FILE = TESTS / "contracts" / "daily_briefing_v1" / "valid" / "ready_typical.json"
EVENTS_FILE = TESTS / "contracts" / "calendar_snapshot_v1" / "valid" / "typical.json"
PURCHASES = TESTS / "sources" / "projectbudget_v1"
DAY = date(2026, 12, 14)
NOW = datetime(2026, 12, 14, 11, 40, tzinfo=UTC)
ZONE = "America/New_York"
BRIEFING_ID = "ui-2026-12-14-daily-1"

AI_GONE = unavailable(Source.AI_BRIEFING, "missing", "AI Briefing has not written a briefing.")
CALENDAR_GONE = unavailable(Source.CALENDAR, "missing", "No calendar snapshot has been written.")
PURCHASES_GONE = unavailable(Source.PURCHASES, "unreachable", "ProjectBudget could not be reached.")


def stories(tmp_path: Path) -> SourceResult:
    directory = tmp_path / "ai-briefing"
    directory.mkdir(exist_ok=True)
    (directory / ai_briefing.EXPORT_FILE).write_bytes(STORIES_FILE.read_bytes())
    result = ai_briefing.collect(directory, datetime(2026, 11, 19, 17, 0, tzinfo=UTC))
    assert result.available
    return result


def events(tmp_path: Path) -> SourceResult:
    directory = tmp_path / "calendar"
    directory.mkdir(exist_ok=True)
    (directory / calendar_snapshot.SNAPSHOT_FILE).write_bytes(EVENTS_FILE.read_bytes())
    result = calendar_snapshot.collect(directory, datetime(2026, 12, 14, 11, 30, tzinfo=UTC))
    assert result.available
    return result


def purchases() -> SourceResult:
    def handler(request: httpx.Request) -> httpx.Response:
        name = "backlog.json" if request.url.path.endswith("/backlog") else "forecast.json"
        return httpx.Response(200, content=(PURCHASES / name).read_bytes())

    result = projectbudget.collect(
        "http://projectbudget.test:8000",
        "example-token-for-tests-only",
        transport=httpx.MockTransport(handler),
    )
    assert result.available
    return result


@pytest.fixture
def results(tmp_path: Path) -> list[SourceResult]:
    return [stories(tmp_path), events(tmp_path), purchases()]


def composed(results: list[SourceResult], **more: Any) -> dict[str, Any]:
    """A composed briefing, which must be valid against the contract."""
    document = compose(
        briefing_id=BRIEFING_ID,
        local_date=DAY,
        timezone=ZONE,
        generated_at=NOW,
        results=results,
        **more,
    )
    assert exporting.problems(document) == []
    return document


def by_source(results: list[SourceResult]) -> dict[Source, SourceResult]:
    return {result.source: result for result in results}


def leaves(value: Any) -> set[str]:
    """Every string anywhere in a value."""
    if isinstance(value, str):
        return {value}
    if isinstance(value, dict):
        return set().union(*(leaves(inner) for inner in value.values()), set())
    if isinstance(value, list | tuple):
        return set().union(*(leaves(inner) for inner in value), set())
    return set()


def addresses(value: Any) -> set[str]:
    return {text for text in leaves(value) if text.startswith(("http://", "https://"))}


def text_of(document: dict[str, Any]) -> str:
    return exporting.file_bytes(document).decode("utf-8")


# --- a normal day -----------------------------------------------------------------------------


def test_a_normal_day_is_ready_with_a_section_for_each_source(results: list[SourceResult]) -> None:
    document = composed(results)
    assert document["status"] == "ready"
    assert document["degraded_reasons"] == []
    assert (document["schema_version"], document["cadence"]) == ("integrated_briefing.v1", "daily")
    assert (document["briefing_id"], document["local_date"], document["timezone"]) == (
        BRIEFING_ID,
        "2026-12-14",
        ZONE,
    )
    assert document["generated_at"] == "2026-12-14T11:40:00Z"
    # The fixed order, whatever order the results were given in.
    assert list(document["sections"]) == ["calendar", "ai_briefing", "purchases"]
    assert composed(list(reversed(results))) == document
    assert all(s["source_status"] == "available" for s in document["sections"].values())
    assert (document["synthesis_notes"], document["quarantine_notices"]) == ([], [])


def test_ai_briefings_section_is_carried_through_unchanged(results: list[SourceResult]) -> None:
    original = json.loads(STORIES_FILE.read_text(encoding="utf-8"))
    section = composed(results)["sections"]["ai_briefing"]
    assert section["stories"] == original["stories"]  # field for field, in its order
    assert section["watchlist"] == original["watchlist"]
    assert section["concept_note"] == original["concept_note"]
    assert section["briefing_id"] == original["briefing_id"]
    assert section["briefing_status"] == original["status"]


def test_ai_briefings_own_degraded_reasons_stay_in_its_section(tmp_path: Path) -> None:
    file = STORIES_FILE.with_name("degraded.json")
    directory = tmp_path / "degraded"
    directory.mkdir()
    (directory / ai_briefing.EXPORT_FILE).write_bytes(file.read_bytes())
    original = json.loads(file.read_text(encoding="utf-8"))
    now = datetime.fromisoformat(f"{original['local_date']}T17:00:00+00:00")
    result = ai_briefing.collect(directory, now)
    assert result.available
    document = composed([result, events(tmp_path), purchases()])
    section = document["sections"]["ai_briefing"]
    assert section["briefing_status"] == "degraded"
    assert section["degraded_reasons"] == original["degraded_reasons"]
    assert section["stories"] == original["stories"]


def test_events_and_purchases_are_the_contracts_fields_unchanged(
    results: list[SourceResult],
) -> None:
    document = composed(results)
    found = by_source(results)
    shown_events = document["sections"]["calendar"]["events"]
    assert shown_events == [dict(item.fields) for item in found[Source.CALENDAR].items]
    section = document["sections"]["purchases"]
    given = found[Source.PURCHASES]
    assert [item["item_id"] for item in section["items"]] == [i.item_id for i in given.items]
    allowed = {"item_id", "name", "priority", "quantity_to_buy", "line_total", "planned_month"}
    for shown, item in zip(section["items"], given.items, strict=True):
        assert set(shown) <= allowed
        assert shown == {name: item.fields[name] for name in shown}
        assert {"item_id", "name", "priority", "quantity_to_buy"} <= set(shown)
    assert section["total_to_buy"] == given.details["total_to_buy"]
    assert section["total_is_lower_bound"] == given.details["total_is_lower_bound"]
    # The figures the contract has no place for are not invented a place.
    assert "available_budget" not in text_of(document)


def test_the_document_shares_nothing_with_what_it_was_built_from(
    results: list[SourceResult],
) -> None:
    document = composed(results)
    before = text_of(composed(results))
    document["sections"]["ai_briefing"]["stories"][0]["evidence"][0]["url"] = (
        "https://changed.test/"
    )
    document["sections"]["purchases"]["total_to_buy"]["minor"] = -1
    assert text_of(composed(results)) == before


def test_the_generation_time_is_an_instant_in_utc(results: list[SourceResult]) -> None:
    eastern = datetime.fromisoformat("2026-12-14T06:40:00.123456-05:00")
    document = compose(
        briefing_id=BRIEFING_ID,
        local_date=DAY,
        timezone=ZONE,
        generated_at=eastern,
        results=results,
    )
    assert document["generated_at"] == "2026-12-14T11:40:00Z"
    with pytest.raises(ValueError, match="time zone"):
        compose(
            briefing_id=BRIEFING_ID,
            local_date=DAY,
            timezone=ZONE,
            generated_at=datetime(2026, 12, 14, 11, 40),
            results=results,
        )


def test_the_identifier_names_the_day_and_the_attempt() -> None:
    assert composing.briefing_identifier(DAY, 1) == "ui-2026-12-14-daily-1"
    assert composing.briefing_identifier(DAY, 3) == "ui-2026-12-14-daily-3"
    with pytest.raises(ValueError, match="from 1"):
        composing.briefing_identifier(DAY, 0)


def test_one_result_is_needed_for_each_source(results: list[SourceResult]) -> None:
    for wrong in (results[:2], [*results, results[0]], []):
        with pytest.raises(ComposeError, match="each of the three sources"):
            composed(wrong)


# --- unavailable sources ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("gone", "reason"),
    [
        (AI_GONE, "AI Briefing: AI Briefing has not written a briefing."),
        (CALENDAR_GONE, "Calendar: No calendar snapshot has been written."),
        (PURCHASES_GONE, "Purchases: ProjectBudget could not be reached."),
    ],
    ids=["ai_briefing", "calendar", "purchases"],
)
def test_one_unavailable_source_gives_degraded_with_that_source_named_and_the_others_present(
    results: list[SourceResult], gone: SourceResult, reason: str
) -> None:
    whole = composed(results)
    document = composed([gone if r.source is gone.source else r for r in results])
    assert document["status"] == "degraded"
    assert document["degraded_reasons"] == [reason]
    for name, section in document["sections"].items():
        if name == gone.source.value:
            assert section["source_status"] == "unavailable"
            assert section["unavailable_reason"] == gone.reason
            lists = [value for value in section.values() if isinstance(value, list)]
            assert lists
            assert all(value == [] for value in lists)
            assert set(section) <= {
                "source_status",
                "unavailable_reason",
                "events",
                "stories",
                "watchlist",
                "items",
            }
        else:
            assert section == whole["sections"][name]  # present, and exactly as on a normal day


def test_two_unavailable_sources_are_both_named_in_section_order(
    results: list[SourceResult],
) -> None:
    document = composed([PURCHASES_GONE, CALENDAR_GONE, by_source(results)[Source.AI_BRIEFING]])
    assert document["status"] == "degraded"
    assert document["degraded_reasons"] == [
        "Calendar: No calendar snapshot has been written.",
        "Purchases: ProjectBudget could not be reached.",
    ]
    assert len(document["sections"]["ai_briefing"]["stories"]) == 3


def test_all_sources_unavailable_gives_empty() -> None:
    document = composed([AI_GONE, CALENDAR_GONE, PURCHASES_GONE])
    assert document["status"] == "empty"
    assert document["degraded_reasons"] == []
    assert (document["synthesis_notes"], document["quarantine_notices"]) == ([], [])
    # Each section still says why it has nothing.
    assert {name: s["unavailable_reason"] for name, s in document["sections"].items()} == {
        "calendar": CALENDAR_GONE.reason,
        "ai_briefing": AI_GONE.reason,
        "purchases": PURCHASES_GONE.reason,
    }


def test_nothing_to_show_is_empty_even_when_a_source_answered() -> None:
    quiet_calendar = SourceResult(Source.CALENDAR, available=True, details={"timezone": ZONE})
    nothing_to_buy = SourceResult(
        Source.PURCHASES,
        available=True,
        details={"total_to_buy": {"minor": 0, "currency": "USD"}, "total_is_lower_bound": False},
    )
    document = composed(
        [AI_GONE, quiet_calendar, nothing_to_buy], reasons=["Synthesis did not run."]
    )
    assert document["status"] == "empty"
    assert document["degraded_reasons"] == []
    assert document["sections"]["calendar"] == {"source_status": "available", "events": []}


def test_a_reason_from_the_caller_makes_the_briefing_degraded(results: list[SourceResult]) -> None:
    document = composed(results, reasons=["Screening could not run, so no notes were written."])
    assert document["status"] == "degraded"
    assert document["degraded_reasons"] == ["Screening could not run, so no notes were written."]
    # Reasons are held to the contract's limits.
    long = composed(results, reasons=["x" * 500])
    assert len(long["degraded_reasons"][0]) == 200
    many = composed(results, reasons=[f"Reason {n}." for n in range(30)])
    assert len(many["degraded_reasons"]) == 10


# --- quarantine -------------------------------------------------------------------------------


def others(results: list[SourceResult], held: set[tuple[Source, str]]) -> set[str]:
    return set().union(
        *(
            leaves(dict(item.fields)) | {item.item_id}
            for result in results
            for item in result.items
            if (item.source, item.item_id) not in held
        )
    )


@pytest.mark.parametrize(
    ("source", "position", "label"),
    [
        (Source.AI_BRIEFING, 1, "AI Briefing story 2 of 3 was held back by screening."),
        (Source.AI_BRIEFING, 3, "AI Briefing watch list item 1 of 1 was held back by screening."),
        (Source.CALENDAR, 0, "Calendar event 1 of 2 was held back by screening."),
        (Source.PURCHASES, 2, "Purchase 3 of 5 was held back by screening."),
    ],
    ids=["story", "watch item", "event", "purchase"],
)
def test_a_quarantined_items_text_and_links_appear_nowhere_in_the_file(
    results: list[SourceResult], source: Source, position: int, label: str
) -> None:
    item = by_source(results)[source].items[position]
    held = {(source, item.item_id)}
    document = composed(results, quarantined=held)
    written = text_of(document)
    # Everything the item says that no other item also says: its text, and its links.
    its_own = (leaves(dict(item.fields)) | {r.url for r in item.references}) - others(results, held)
    its_own -= {item.item_id}
    assert its_own
    for text in its_own:
        assert json.dumps(text, ensure_ascii=False)[1:-1] not in written, text
    for reference in item.references:
        assert reference.url not in addresses(document)
    # A notice stands in its place, made of nothing the source wrote but its identifier.
    assert document["quarantine_notices"] == [
        {"item_id": item.item_id, "source": source.value, "label": label}
    ]
    assert document["status"] == "degraded"
    assert document["degraded_reasons"] == ["Screening held back one item."]
    # Every other item is still shown.
    shown = leaves(document["sections"])
    for result in results:
        for other in result.items:
            if other is not item:
                assert other.item_id in shown


def test_the_concept_note_goes_with_its_story(results: list[SourceResult]) -> None:
    original = json.loads(STORIES_FILE.read_text(encoding="utf-8"))
    related = original["concept_note"]["related_item_id"]
    kept = composed(results, quarantined={(Source.AI_BRIEFING, "i2")})
    assert kept["sections"]["ai_briefing"]["concept_note"] == original["concept_note"]
    dropped = composed(results, quarantined={(Source.AI_BRIEFING, related)})
    assert "concept_note" not in dropped["sections"]["ai_briefing"]
    assert original["concept_note"]["body"] not in text_of(dropped)


def test_several_quarantined_items_each_get_a_notice(results: list[SourceResult]) -> None:
    found = by_source(results)
    held = {(Source.AI_BRIEFING, "i1"), (Source.AI_BRIEFING, "i3"), (Source.CALENDAR, "e2")}
    document = composed(results, quarantined=held)
    assert [(n["source"], n["item_id"]) for n in document["quarantine_notices"]] == [
        ("calendar", "e2"),
        ("ai_briefing", "i1"),
        ("ai_briefing", "i3"),
    ]
    assert document["degraded_reasons"] == ["Screening held back 3 items."]
    assert [s["item_id"] for s in document["sections"]["ai_briefing"]["stories"]] == ["i2"]
    assert len(document["sections"]["calendar"]["events"]) == len(found[Source.CALENDAR].items) - 1


def test_a_briefing_of_nothing_but_notices_is_degraded_not_empty() -> None:
    one = Item("e1", Source.CALENDAR, ItemKind.EVENT, {"item_id": "e1", "title": "Marker-Held-5c"})
    calendar = SourceResult(Source.CALENDAR, available=True, items=(one,))
    document = composed([AI_GONE, calendar, PURCHASES_GONE], quarantined={(Source.CALENDAR, "e1")})
    assert document["status"] == "degraded"
    assert len(document["quarantine_notices"]) == 1
    assert "Marker-Held" not in text_of(document)


def many_events(count: int) -> SourceResult:
    return SourceResult(
        Source.CALENDAR,
        available=True,
        items=tuple(
            Item(
                f"e{n}",
                Source.CALENDAR,
                ItemKind.EVENT,
                {
                    "item_id": f"e{n}",
                    "title": f"Marker-Event-{n:03d}-end",
                    "start": "2026-12-14T15:00:00Z",
                    "end": "2026-12-14T16:00:00Z",
                    "all_day": False,
                    "calendar_label": "Personal",
                },
            )
            for n in range(1, count + 1)
        ),
    )


@pytest.mark.parametrize(
    ("held", "listed", "reason"),
    [
        (49, 49, "Screening held back 49 items."),
        (50, 50, "Screening held back 50 items."),
        (51, 50, "Screening held back 51 items; the first 50 are listed."),
        (200, 50, "Screening held back 200 items; the first 50 are listed."),
    ],
)
def test_more_held_items_than_the_contract_has_notices_for_still_exports(
    tmp_path: Path, held: int, listed: int, reason: str
) -> None:
    # The calendar contract allows 200 events and this one allows 50 notices.
    calendar = many_events(200)
    quarantined = {(Source.CALENDAR, f"e{n}") for n in range(1, held + 1)}
    document = composed([AI_GONE, calendar, PURCHASES_GONE], quarantined=quarantined)
    notices = document["quarantine_notices"]
    assert [notice["item_id"] for notice in notices] == [f"e{n}" for n in range(1, listed + 1)]
    assert notices[-1]["label"] == f"Calendar event {listed} of 200 was held back by screening."
    assert document["status"] == "degraded"
    assert reason in document["degraded_reasons"]
    # Every held item is left out, listed or not, and every other event is shown.
    written = text_of(document)
    for n in range(1, held + 1):
        assert f"Marker-Event-{n:03d}-end" not in written
    shown = [event["item_id"] for event in document["sections"]["calendar"]["events"]]
    assert shown == [f"e{n}" for n in range(held + 1, 201)]
    export(document, tmp_path / "export")


def test_an_identifier_is_quarantined_only_in_the_source_named(results: list[SourceResult]) -> None:
    document = composed(results, quarantined={(Source.CALENDAR, "i1"), (Source.PURCHASES, "e1")})
    assert document["status"] == "ready"
    assert document["quarantine_notices"] == []


# --- synthesis notes --------------------------------------------------------------------------


def note(*cites: str, **changes: Any) -> dict[str, Any]:
    return {
        "note_id": "n1",
        "kind": "observation",
        "text": "Marker-Note-31: a synthetic note connecting two items.",
        "cites": list(cites),
        **changes,
    }


def test_notes_are_placed_and_marked_as_written_by_a_model(results: list[SourceResult]) -> None:
    document = composed(
        results, notes=[note("i1", "e1"), note("i2", note_id="n2", kind="inference")]
    )
    assert document["status"] == "ready"
    assert document["synthesis_notes"] == [
        {**note("i1", "e1"), "written_by": "model"},
        {**note("i2", note_id="n2", kind="inference"), "written_by": "model"},
    ]


def test_a_note_cannot_say_who_wrote_it_or_carry_anything_else(results: list[SourceResult]) -> None:
    sneaky = note("i1", written_by="owner", url="https://example.org/not-collected", extra=1)
    (placed,) = composed(results, notes=[sneaky])["synthesis_notes"]
    assert placed == {**note("i1"), "written_by": "model"}


@pytest.mark.parametrize(
    "cites",
    [["not-an-item"], ["i1", "not-an-item"], [7], ["I1"]],
    ids=["unknown", "one unknown", "not text", "wrong case"],
)
def test_a_note_citing_an_item_that_is_not_in_the_briefing_is_refused(
    results: list[SourceResult], cites: list[Any]
) -> None:
    with pytest.raises(ComposeError, match="not shown") as caught:
        composed(results, notes=[note(*cites)])
    assert "Marker" not in str(caught.value)


def test_a_note_citing_a_quarantined_item_is_refused(results: list[SourceResult]) -> None:
    with pytest.raises(ComposeError, match="not shown"):
        composed(results, notes=[note("i1", "i2")], quarantined={(Source.AI_BRIEFING, "i2")})


def test_a_note_citing_an_identifier_two_sources_share_is_refused(
    results: list[SourceResult],
) -> None:
    twin = Item(
        "i1",
        Source.CALENDAR,
        ItemKind.EVENT,
        dict(by_source(results)[Source.CALENDAR].items[0].fields) | {"item_id": "i1"},
    )
    calendar = SourceResult(Source.CALENDAR, available=True, items=(twin,))
    with_twin = [calendar if r.source is Source.CALENDAR else r for r in results]
    with pytest.raises(ComposeError, match="two shown items share"):
        composed(with_twin, notes=[note("i1")])
    assert composed(with_twin, notes=[note("i2")])["status"] == "ready"  # an unshared one is fine


def test_a_note_lacking_a_field_is_refused(results: list[SourceResult]) -> None:
    incomplete = note("i1")
    del incomplete["kind"]
    with pytest.raises(ComposeError, match="lacks kind"):
        composed(results, notes=[incomplete])


# --- links ------------------------------------------------------------------------------------


def test_every_link_comes_from_a_collected_item(results: list[SourceResult]) -> None:
    collected = {
        reference.url
        for result in results
        for item in result.items
        for reference in item.references
    }
    assert collected
    for more in (
        {},
        {"notes": [note("i1", "e1")]},
        {"quarantined": {(Source.AI_BRIEFING, "i1")}},
        {"reasons": ["Synthesis did not run."]},
    ):
        document = composed(results, **more)
        assert addresses(document)
        assert addresses(document) <= collected
        assert all(a.startswith(("http://", "https://")) for a in addresses(document))


def test_a_link_no_item_collected_is_refused(results: list[SourceResult]) -> None:
    # An item whose fields carry an address that is not among its references cannot have
    # come from an adapter. Compose refuses it rather than pass the address on.
    forged = Item(
        "w9",
        Source.AI_BRIEFING,
        ItemKind.WATCH_ITEM,
        {
            "item_id": "w9",
            "headline": "A synthetic headline",
            "url": "https://not-collected.test/x",
        },
        references=(Reference("A synthetic headline", "https://example.org/collected"),),
    )
    given = by_source(results)[Source.AI_BRIEFING]
    tampered = SourceResult(
        Source.AI_BRIEFING, available=True, items=(*given.items, forged), details=given.details
    )
    with pytest.raises(ComposeError, match="no collected item has") as caught:
        composed([tampered if r.source is Source.AI_BRIEFING else r for r in results])
    assert "not-collected" not in str(caught.value)


# --- export -----------------------------------------------------------------------------------


def names(directory: Path) -> list[str]:
    return sorted(str(p.relative_to(directory).as_posix()) for p in directory.rglob("*"))


def test_export_writes_the_current_file_and_an_archive_copy(
    results: list[SourceResult], tmp_path: Path
) -> None:
    document = composed(results)
    directory = tmp_path / "export"
    written = export(document, directory)
    assert written.latest == directory / "latest.json"
    assert written.archived == directory / "archive" / f"{BRIEFING_ID}.json"
    assert names(directory) == ["archive", f"archive/{BRIEFING_ID}.json", "latest.json"]
    assert written.latest.read_bytes() == written.archived.read_bytes()
    assert json.loads(written.latest.read_text(encoding="utf-8")) == document
    assert exporting.problems(json.loads(written.latest.read_bytes())) == []


def test_exporting_the_same_briefing_again_changes_nothing(
    results: list[SourceResult], tmp_path: Path
) -> None:
    directory = tmp_path / "export"
    first = export(composed(results), directory).latest.read_bytes()
    second = export(composed(list(reversed(results))), directory).latest.read_bytes()
    assert first == second
    assert names(directory) == ["archive", f"archive/{BRIEFING_ID}.json", "latest.json"]


def test_a_later_briefing_replaces_the_current_file_and_keeps_the_earlier_archive(
    results: list[SourceResult], tmp_path: Path
) -> None:
    export(composed(results), tmp_path)
    later = composed(results) | {"briefing_id": "ui-2026-12-14-daily-2"}
    export(later, tmp_path)
    assert (
        json.loads((tmp_path / "latest.json").read_bytes())["briefing_id"] == later["briefing_id"]
    )
    assert names(tmp_path / "archive") == [f"{BRIEFING_ID}.json", "ui-2026-12-14-daily-2.json"]


def test_text_is_written_as_it_is(tmp_path: Path) -> None:
    title = 'Café ☕ <script>alert("x")</script> & more'
    one = Item(
        "e1",
        Source.CALENDAR,
        ItemKind.EVENT,
        {
            "item_id": "e1",
            "title": title,
            "start": "2026-12-14T15:00:00Z",
            "end": "2026-12-14T16:00:00Z",
            "all_day": False,
            "calendar_label": "Personal",
        },
    )
    calendar = SourceResult(Source.CALENDAR, available=True, items=(one,))
    written = export(composed([AI_GONE, calendar, PURCHASES_GONE]), tmp_path)
    assert "Café ☕" in written.latest.read_text(encoding="utf-8")
    assert (
        json.loads(written.latest.read_bytes())["sections"]["calendar"]["events"][0]["title"]
        == title
    )


def broken(results: list[SourceResult]) -> list[tuple[str, dict[str, Any], str]]:
    whole = composed(results)

    def changed(path: list[Any], value: Any) -> dict[str, Any]:
        document: dict[str, Any] = json.loads(json.dumps(whole))
        target: Any = document
        for key in path[:-1]:
            target = target[key]
        if value is ...:
            del target[path[-1]]
        else:
            target[path[-1]] = value
        return document

    stories_path = ["sections", "ai_briefing", "stories", 0]
    return [
        ("a missing field", changed(["status"], ...), "(document): required"),
        ("an unknown field", changed(["delivered_to"], "someone"), "additionalProperties"),
        ("a date that does not exist", changed(["local_date"], "2026-02-31"), "local_date: format"),
        (
            "ready with reasons",
            changed(["degraded_reasons"], ["Why."]),
            "degraded_reasons: maxItems",
        ),
        (
            "text over its limit",
            changed([*stories_path, "headline"], "Marker-Too-Long-88 " * 20),
            "sections/ai_briefing/stories/0/headline: maxLength",
        ),
        (
            "a link that is not http",
            changed(
                [*stories_path, "evidence", 0, "url"], "javascript:alert(1)//Marker-Too-Long-88"
            ),
            "sections/ai_briefing/stories/0/evidence/0/url: pattern",
        ),
        (
            "too many stories",
            changed(
                ["sections", "ai_briefing", "stories"],
                whole["sections"]["ai_briefing"]["stories"] * 2,
            ),
            "stories: maxItems",
        ),
        (
            "the wrong contract",
            changed(["schema_version"], "integrated_briefing.v2"),
            "schema_version: const",
        ),
    ]


def test_an_invalid_document_is_never_written(results: list[SourceResult], tmp_path: Path) -> None:
    previous = export(composed(results), tmp_path).latest.read_bytes()
    before = names(tmp_path)
    cases = broken(results)
    assert len(cases) == 8
    for what, document, expected in cases:
        document["briefing_id"] = "ui-2026-12-14-daily-9"
        with pytest.raises(ExportError, match="not valid") as caught:
            export(document, tmp_path)
        assert expected in str(caught.value), what
        # The refusal says where and which rule, never what the text was.
        assert "Marker" not in str(caught.value), what
        # Nothing was written: no new file, and the previous briefing is whole.
        assert names(tmp_path) == before, what
        assert (tmp_path / "latest.json").read_bytes() == previous, what


def test_an_invalid_document_creates_no_directory(
    results: list[SourceResult], tmp_path: Path
) -> None:
    document = composed(results)
    del document["sections"]
    with pytest.raises(ExportError):
        export(document, tmp_path / "export")
    assert not (tmp_path / "export").exists()


@pytest.mark.parametrize("fails_at", ["fsync", "rename of the archive copy", "rename of latest"])
def test_an_interrupted_write_leaves_the_previous_file_intact(
    results: list[SourceResult],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fails_at: str,
) -> None:
    previous = export(composed(results), tmp_path).latest.read_bytes()
    later = composed(results, reasons=["Synthesis did not run."]) | {
        "briefing_id": "ui-2026-12-14-daily-2"
    }
    real_replace = os.replace

    def failing_fsync(descriptor: int) -> None:
        raise OSError("simulated: the disk is full")

    def failing_replace(source: Any, target: Any) -> None:
        wanted = "latest.json" if fails_at == "rename of latest" else "daily-2.json"
        if Path(target).name.endswith(wanted):
            raise OSError("simulated: interrupted")
        real_replace(source, target)

    if fails_at == "fsync":
        monkeypatch.setattr(os, "fsync", failing_fsync)
    else:
        monkeypatch.setattr(os, "replace", failing_replace)

    with pytest.raises(ExportError, match="could not be written: OSError"):
        export(later, tmp_path)

    # The current file is the previous briefing, whole and valid.
    assert (tmp_path / "latest.json").read_bytes() == previous
    assert exporting.problems(json.loads((tmp_path / "latest.json").read_bytes())) == []
    # No temporary file is left for a consumer to trip over.
    assert not [name for name in names(tmp_path) if name.endswith(".tmp")]
    monkeypatch.undo()
    # And the same export succeeds once the fault is gone.
    assert json.loads(export(later, tmp_path).latest.read_bytes()) == later


def test_a_reader_never_sees_a_partial_current_file(
    results: list[SourceResult], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    previous = export(composed(results), tmp_path).latest.read_bytes()
    later = composed(results) | {"briefing_id": "ui-2026-12-14-daily-2"}
    seen: list[bytes] = []
    real_replace = os.replace

    def watching(source: Any, target: Any) -> None:
        # Just before each rename, the current file is still the previous one, whole.
        seen.append((tmp_path / "latest.json").read_bytes())
        real_replace(source, target)

    monkeypatch.setattr(os, "replace", watching)
    export(later, tmp_path)
    assert seen == [previous, previous]


def test_the_export_directory_comes_from_the_argument_then_the_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv(exporting.EXPORT_ENV, raising=False)
    with pytest.raises(ExportError, match=exporting.EXPORT_ENV):
        exporting.export_directory()
    monkeypatch.setenv(exporting.EXPORT_ENV, str(tmp_path / "from-env"))
    assert exporting.export_directory() == tmp_path / "from-env"
    assert exporting.export_directory(tmp_path / "given") == tmp_path / "given"


# --- the contract's own examples --------------------------------------------------------------


def test_the_contracts_example_documents_can_be_exported(tmp_path: Path) -> None:
    examples = TESTS / "contracts" / "integrated_briefing_v1"
    for file in sorted((examples / "valid").glob("*.json")):
        document = json.loads(file.read_text(encoding="utf-8"))
        written = export(document, tmp_path / file.stem)
        assert json.loads(written.latest.read_bytes()) == document
    for file in sorted((examples / "invalid").glob("*.json")):
        with pytest.raises(ExportError):
            export(json.loads(file.read_text(encoding="utf-8")), tmp_path / "refused")
    assert not (tmp_path / "refused").exists()
