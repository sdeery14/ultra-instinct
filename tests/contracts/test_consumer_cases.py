"""The consumer cases published for ``integrated_briefing.v1`` (ADR-003 decision 4).

``integrated_briefing_v1_consumer/cases.json`` says, for an export file at a moment,
whether a consumer shows the briefing and why not. The standalone reference consumer
published beside the fixtures must give that answer on every case.

The reference renderer is also checked for the things a consumer must never get wrong:
text is escaped, only plain web addresses from the file become links, and nothing remote
is loaded.

The two guides under ``docs/integration/`` are checked against the files they point to.

Adapted from AI Briefing's ``test_consumer_cases.py``. There, the application's own
acceptance function is held to the same cases; here the application writes this file and
does not read it, so there is no second statement of the rule to compare.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest
import reference_consumer

from ultra_instinct.contracts import contract_validator, load_schema

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = Path(__file__).parent
EXAMPLES = CONTRACTS / "integrated_briefing_v1"
GUIDES = REPO_ROOT / "docs" / "integration"
CONSUMER_GUIDE = GUIDES / "integrated-briefing-consumer.md"
SNAPSHOT_GUIDE = GUIDES / "calendar-snapshot-producer.md"
SCHEMA = load_schema("integrated_briefing.v1")
SNAPSHOT_SCHEMA = load_schema("calendar_snapshot.v1")
MANIFEST: dict[str, Any] = json.loads((EXAMPLES / "manifest.json").read_text(encoding="utf-8"))
PUBLISHED: dict[str, Any] = json.loads(
    (CONTRACTS / "integrated_briefing_v1_consumer" / "cases.json").read_text(encoding="utf-8")
)
REASONS = {"accepted", "missing", "too_large", "not_json", "invalid", "stale", "future", "empty"}


def moment(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def contents(file: str | None) -> bytes | None:
    return None if file is None else (CONTRACTS / file).read_bytes()


def example(file: str) -> dict[str, Any]:
    document: dict[str, Any] = json.loads((EXAMPLES / file).read_text(encoding="utf-8"))
    return document


def every_case() -> list[tuple[str, str | None, str, str, str]]:
    """The named cases, then every example document at the default moment."""
    cases = [
        (c["name"], c["file"], c["now"], c["outcome"], c["reason"]) for c in PUBLISHED["cases"]
    ]
    at = PUBLISHED["default_now"]
    for entry in MANIFEST["valid"]:
        expected = (
            ("omit", "empty")
            if example(entry["file"])["status"] == "empty"
            else ("render", "accepted")
        )
        cases.append((entry["file"], f"integrated_briefing_v1/{entry['file']}", at, *expected))
    for entry in MANIFEST["invalid"]:
        file = f"integrated_briefing_v1/{entry['file']}"
        cases.append((entry["file"], file, at, "omit", "invalid"))
    return cases


CASES = every_case()


def test_the_cases_file_is_well_formed() -> None:
    names = [case["name"] for case in PUBLISHED["cases"]]
    assert len(names) == len(set(names))
    for case in PUBLISHED["cases"]:
        assert set(case) == {"name", "file", "now", "outcome", "reason"}
        assert case["outcome"] in ("render", "omit")
        assert case["reason"] in REASONS
        assert (case["outcome"] == "render") == (case["reason"] == "accepted")
        assert moment(case["now"]).tzinfo is not None
        assert case["file"] is None or (CONTRACTS / case["file"]).is_file()
    # Every reason a file on disk can produce has a named case. `too_large` is made in
    # a test instead of being stored as a megabyte of fixture.
    assert {case["reason"] for case in PUBLISHED["cases"]} == REASONS - {"too_large"}


@pytest.mark.parametrize(("name", "file", "now", "outcome", "reason"), CASES)
def test_the_reference_consumer_agrees_with_every_case(
    name: str, file: str | None, now: str, outcome: str, reason: str
) -> None:
    assert reference_consumer.decide(contents(file), moment(now), SCHEMA) == (outcome, reason), name


def test_the_unknown_time_zone_case_is_valid_against_the_schema_alone() -> None:
    # So the case shows the consumer's own check of the time zone, not the schema's.
    file = CONTRACTS / "integrated_briefing_v1_consumer" / "unknown_timezone.json"
    document = json.loads(file.read_text(encoding="utf-8"))
    assert list(contract_validator(SCHEMA).iter_errors(document)) == []


def test_an_oversized_file_is_left_out() -> None:
    data = b" " * (reference_consumer.MAX_BYTES + 1)
    at = moment(PUBLISHED["default_now"])
    assert reference_consumer.decide(data, at, SCHEMA) == ("omit", "too_large")
    assert reference_consumer.MAX_BYTES == 1_000_000


def test_the_largest_valid_briefing_is_well_under_the_size_limit() -> None:
    size = (EXAMPLES / "valid" / "ready_at_limits.json").stat().st_size
    assert size < reference_consumer.MAX_BYTES // 2


def test_a_file_nested_too_deeply_is_left_out() -> None:
    data = b"[" * 100_000 + b"]" * 100_000
    at = moment(PUBLISHED["default_now"])
    assert reference_consumer.decide(data, at, SCHEMA) == ("omit", "invalid")


def test_the_reference_consumer_does_not_depend_on_this_package() -> None:
    source = Path(reference_consumer.__file__).read_text(encoding="utf-8")
    imported = re.findall(r"^(?:from|import) (\S+)", source, flags=re.MULTILINE)
    assert "ultra_instinct" not in " ".join(imported)
    assert {name.split(".")[0] for name in imported} <= {
        "__future__",
        "json",
        "re",
        "datetime",
        "html",
        "typing",
        "zoneinfo",
        "jsonschema",
    }


# --- rendering --------------------------------------------------------------------------------


class Page(HTMLParser):
    """What a browser or mail client would make of the fragment."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[str] = []
        self.links: list[str] = []
        self.attributes: set[str] = set()
        self.text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag)
        self.attributes.update(name for name, _ in attrs)
        self.links += [value or "" for name, value in attrs if name == "href"]

    def handle_data(self, data: str) -> None:
        self.text.append(data)


def parse(content: dict[str, Any]) -> Page:
    parsed = Page()
    parsed.feed(reference_consumer.render_html(content))
    return parsed


def page(file: str) -> tuple[Page, dict[str, Any]]:
    content = example(file)
    return parse(content), content


def flat(text: str) -> str:
    return " ".join(text.split())


def shown(parsed: Page) -> str:
    return flat(" ".join(parsed.text))


def links_in(content: dict[str, Any]) -> set[str]:
    section = content["sections"]["ai_briefing"]
    known = {e["url"] for s in section["stories"] for e in s["evidence"]}
    return known | {item["url"] for item in section["watchlist"]}


RENDERED = [e["file"] for e in MANIFEST["valid"] if example(e["file"])["status"] != "empty"]
# The renderer's own markup. No tag that loads anything: no img, link, script, style,
# iframe, object, video, audio or form.
ALLOWED_TAGS = {"section", "h2", "h3", "h4", "p", "em", "small", "strong", "ul", "li", "a"}


@pytest.mark.parametrize("file", RENDERED)
def test_a_rendered_briefing_has_only_the_renderers_own_markup(file: str) -> None:
    parsed, _content = page(file)
    assert set(parsed.tags) <= ALLOWED_TAGS
    # `href` is the only attribute that holds an address, so nothing remote is loaded.
    assert parsed.attributes <= {"href", "rel"}


@pytest.mark.parametrize("file", RENDERED)
def test_every_link_is_a_plain_web_address_from_the_briefing(file: str) -> None:
    parsed, content = page(file)
    assert set(parsed.links) == links_in(content)
    for address in parsed.links:
        assert address.startswith(("https://", "http://"))


@pytest.mark.parametrize("file", RENDERED)
def test_every_field_a_reader_needs_is_shown(file: str) -> None:
    parsed, content = page(file)
    text = shown(parsed)
    sections = content["sections"]
    for reason in content["degraded_reasons"]:
        assert flat(reason) in text
    for notice in content["quarantine_notices"]:
        assert flat(notice["label"]) in text
    for note in content["synthesis_notes"]:
        assert flat(note["text"]) in text
        assert note["kind"].capitalize() in text
    for section in sections.values():
        if section["source_status"] == "unavailable":
            assert flat(section["unavailable_reason"]) in text
    for event in sections["calendar"]["events"]:
        assert flat(event["title"]) in text
        assert flat(event["calendar_label"]) in text
    for story in sections["ai_briefing"]["stories"]:
        for field in ("headline", "summary", "why_it_matters", "class", "confidence"):
            assert flat(story[field]) in text
        for evidence in story["evidence"]:
            assert flat(evidence["title"]) in text
            assert flat(evidence["source_name"]) in text
    for item in sections["ai_briefing"]["watchlist"]:
        assert flat(item["headline"]) in text
    for reason in sections["ai_briefing"].get("degraded_reasons", []):
        assert flat(reason) in text
    if "concept_note" in sections["ai_briefing"]:
        assert flat(sections["ai_briefing"]["concept_note"]["body"]) in text
    for item in sections["purchases"]["items"]:
        assert flat(item["name"]) in text


@pytest.mark.parametrize("file", RENDERED)
def test_no_identifier_is_shown_to_the_reader(file: str) -> None:
    parsed, content = page(file)
    words = set(re.findall(r"[A-Za-z0-9._-]+", shown(parsed)))
    hidden = {content["briefing_id"]} | {n["note_id"] for n in content["synthesis_notes"]}
    hidden |= {s["story_id"] for s in content["sections"]["ai_briefing"]["stories"]}
    hidden |= {s["decision_id"] for s in content["sections"]["ai_briefing"]["stories"]}
    assert not hidden & words


def test_a_note_is_marked_as_model_written_and_says_what_it_rests_on() -> None:
    parsed, _content = page("valid/ready_typical.json")
    text = shown(parsed)
    assert "Written by a model" in text
    assert "Based on: Example planning meeting; Example day off" in text
    assert "Based on: Example day off; Example development 1" in text


def test_a_briefing_without_notes_has_no_notes_heading() -> None:
    parsed, content = page("valid/ready_no_synthesis.json")
    assert content["synthesis_notes"] == []
    assert "Across today" not in shown(parsed)


def test_times_are_shown_in_the_briefings_own_time_zone() -> None:
    parsed, content = page("valid/ready_typical.json")
    assert content["sections"]["calendar"]["events"][0]["start"] == "2026-12-14T15:00:00Z"
    text = shown(parsed)
    assert "2026-12-14 10:00 to 11:00: Example planning meeting" in text
    assert "2026-12-15, all day: Example day off" in text


@pytest.mark.parametrize(
    ("all_day", "start", "end", "expected"),
    [
        # All-day: `end` is the day after the last day.
        (True, "2026-12-14", "2026-12-15", "2026-12-14, all day"),
        (True, "2026-12-14", "2026-12-17", "2026-12-14 to 2026-12-16, all day"),
        (True, "2026-12-31", "2027-01-02", "2026-12-31 to 2027-01-01, all day"),
        # Timed: instants in UTC, shown in the briefing's time zone (New York, UTC-5).
        (False, "2026-12-14T15:00:00Z", "2026-12-14T16:00:00Z", "2026-12-14 10:00 to 11:00"),
        # Exactly 24 hours: the same clock time on the next day.
        (
            False,
            "2026-12-15T03:00:00Z",
            "2026-12-16T03:00:00Z",
            "2026-12-14 22:00 to 2026-12-15 22:00",
        ),
        # Across local midnight.
        (
            False,
            "2026-12-15T04:00:00Z",
            "2026-12-15T06:30:00Z",
            "2026-12-14 23:00 to 2026-12-15 01:30",
        ),
        # Several days.
        (
            False,
            "2026-12-14T14:00:00Z",
            "2026-12-17T22:00:00Z",
            "2026-12-14 09:00 to 2026-12-17 17:00",
        ),
        # Two UTC dates, one local date: no end date is needed.
        (False, "2026-12-14T23:00:00Z", "2026-12-15T01:00:00Z", "2026-12-14 18:00 to 20:00"),
        # An event that ends at local midnight ends on the next date, and says so.
        (
            False,
            "2026-12-15T03:00:00Z",
            "2026-12-15T05:00:00Z",
            "2026-12-14 22:00 to 2026-12-15 00:00",
        ),
    ],
)
def test_an_events_time_shows_when_it_ends_on_another_day(
    all_day: bool, start: str, end: str, expected: str
) -> None:
    content = example("valid/ready_typical.json")
    event = content["sections"]["calendar"]["events"][0]
    event.update(all_day=all_day, start=start, end=end)
    assert list(contract_validator(SCHEMA).iter_errors(content)) == []
    assert f"{expected}: {event['title']}" in shown(parse(content))


def test_amounts_and_a_lower_bound_are_shown_as_given() -> None:
    parsed, _content = page("valid/ready_typical.json")
    text = shown(parsed)
    assert "Example workbench vice (quantity 1, 45.00 USD, planned for 2026-12)" in text
    assert "Example sandpaper assortment (quantity 3)" in text
    assert "Still to buy: at least 45.00 USD" in text


def test_an_unavailable_source_is_named_and_the_rest_is_shown() -> None:
    parsed, _content = page("valid/degraded_source_unavailable.json")
    text = shown(parsed)
    assert "Not available today: ProjectBudget could not be reached." in text
    assert "Example planning meeting" in text
    assert "Example development 1" in text


def test_a_held_back_item_is_named_by_its_label_only() -> None:
    parsed, content = page("valid/degraded_quarantine.json")
    text = shown(parsed)
    assert "Held back: One AI Briefing story was held back by screening." in text
    assert content["quarantine_notices"][0]["item_id"] not in re.findall(r"[A-Za-z0-9]+", text)


def test_text_that_looks_like_markup_is_shown_as_text() -> None:
    parsed, content = page("valid/ready_text_with_markup.json")
    assert not {"script", "b", "img"} & set(parsed.tags)
    text = shown(parsed)
    # The reader sees the characters, exactly as the source wrote them.
    assert flat(content["sections"]["calendar"]["events"][0]["title"]) in text
    assert flat(content["sections"]["purchases"]["items"][0]["name"]) in text
    assert flat(content["synthesis_notes"][0]["text"]) in text
    assert "<script>" in text
    fragment = reference_consumer.render_html(content)
    assert "<script>" not in fragment
    assert "&lt;script&gt;" in fragment
    assert "<img" not in fragment


HOSTILE = '"><script>x</script><img src=https://example.org/x.png onerror=y>'


def every_string_replaced(node: Any, keep: set[str]) -> Any:
    """The same document with every free-text string made hostile."""
    if isinstance(node, dict):
        return {
            key: value if key in keep else every_string_replaced(value, keep)
            for key, value in node.items()
        }
    if isinstance(node, list):
        return [every_string_replaced(value, keep) for value in node]
    return HOSTILE if isinstance(node, str) else node


def test_no_string_in_a_briefing_can_act_as_markup() -> None:
    # Whatever the schema would say of such a document, the renderer must not depend on
    # it. Fields the renderer reads as values, not text, are left alone.
    keep = {"timezone", "source_status", "all_day", "start", "end", "cites", "item_id"}
    content = every_string_replaced(example("valid/ready_typical.json"), keep)
    parsed = parse(content)
    assert set(parsed.tags) <= ALLOWED_TAGS
    assert parsed.attributes <= {"href", "rel"}
    assert parsed.links == []
    assert HOSTILE in " ".join(parsed.text)


def test_an_address_that_is_not_a_web_address_never_becomes_a_link() -> None:
    content = example("valid/ready_typical.json")
    section = content["sections"]["ai_briefing"]
    for story in section["stories"]:
        for evidence in story["evidence"]:
            evidence["url"] = 'javascript:alert(1)"><script>x</script>'
    section["watchlist"] = [{"item_id": "w1", "headline": "A claim", "url": "file:///etc/passwd"}]
    parsed = parse(content)
    assert parsed.links == []
    assert "script" not in parsed.tags


def test_an_address_cannot_break_out_of_its_attribute() -> None:
    content = example("valid/ready_typical.json")
    awkward = "https://example.org/a?x='onmouseover='y&z=1"
    story = content["sections"]["ai_briefing"]["stories"][0]
    story["evidence"] = [dict(story["evidence"][0], url=awkward)]
    parsed = parse(content)
    assert awkward in parsed.links
    assert parsed.attributes <= {"href", "rel"}


def test_text_that_resembles_an_address_is_not_made_into_a_link() -> None:
    # Links come from the address fields of collected items and from nowhere else.
    content = example("valid/ready_typical.json")
    content["synthesis_notes"][0]["text"] = "See https://example.org/elsewhere for more."
    content["sections"]["calendar"]["events"][0]["title"] = "Call https://example.org/meet"
    content["sections"]["purchases"]["items"][0]["name"] = "www.example.org vice"
    parsed = parse(content)
    assert set(parsed.links) == links_in(content)


# --- the guides -------------------------------------------------------------------------------


def test_the_consumer_guide_names_every_reason_and_every_rule() -> None:
    guide = CONSUMER_GUIDE.read_text(encoding="utf-8")
    for reason in sorted(REASONS):
        assert f"`{reason}`" in guide, reason
    for path in (
        "schemas/integrated_briefing.v1.schema.json",
        "tests/contracts/integrated_briefing_v1_consumer/cases.json",
        "tests/contracts/integrated_briefing_v1/manifest.json",
        "tests/contracts/reference_consumer.py",
    ):
        assert path in guide
        assert (REPO_ROOT / path).is_file()
    assert str(reference_consumer.MAX_BYTES // 1_000_000) + " MB" in guide
    # The fixture counts the guide states are the real ones.
    assert f"{len(MANIFEST['valid'])} valid" in guide
    assert f"{len(MANIFEST['invalid'])} documents" in guide


def test_the_consumer_guide_states_every_limit_as_the_schema_has_it() -> None:
    guide = CONSUMER_GUIDE.read_text(encoding="utf-8")
    defs = SCHEMA["$defs"]
    limits = {
        "events": defs["calendar_section"]["properties"]["events"]["maxItems"],
        "stories": defs["ai_briefing_section"]["properties"]["stories"]["maxItems"],
        "watch items": defs["ai_briefing_section"]["properties"]["watchlist"]["maxItems"],
        "purchase items": defs["purchases_section"]["properties"]["items"]["maxItems"],
        "synthesis notes": SCHEMA["properties"]["synthesis_notes"]["maxItems"],
    }
    for name, limit in limits.items():
        assert f"{limit} {name}" in guide, name


def test_the_snapshot_guide_names_the_contract_and_states_its_limits() -> None:
    guide = SNAPSHOT_GUIDE.read_text(encoding="utf-8")
    for path in (
        "schemas/calendar_snapshot.v1.schema.json",
        "tests/contracts/calendar_snapshot_v1/manifest.json",
    ):
        assert path in guide
        assert (REPO_ROOT / path).is_file()
    event = SNAPSHOT_SCHEMA["$defs"]["event"]["properties"]
    assert f"{SNAPSHOT_SCHEMA['properties']['events']['maxItems']} events" in guide
    assert f"{event['title']['maxLength']} characters" in guide
    assert f"{event['calendar_label']['maxLength']} characters" in guide
    # Every field of the contract is named, and nothing the contract leaves out is asked for.
    for field in [*SNAPSHOT_SCHEMA["properties"], *event]:
        assert f"`{field}`" in guide, field
    manifest = json.loads(
        (CONTRACTS / "calendar_snapshot_v1" / "manifest.json").read_text(encoding="utf-8")
    )
    assert f"{len(manifest['valid'])} valid" in guide
    assert f"{len(manifest['invalid'])} documents" in guide


@pytest.mark.parametrize("guide", [CONSUMER_GUIDE, SNAPSHOT_GUIDE], ids=lambda p: p.name)
def test_a_guides_relative_links_resolve(guide: Path) -> None:
    targets = re.findall(
        r"\]\((?!https?://|#)([^)#]+)(?:#[^)]*)?\)", guide.read_text(encoding="utf-8")
    )
    assert targets
    for target in targets:
        assert (guide.parent / target).resolve().exists(), target


@pytest.mark.parametrize("guide", [CONSUMER_GUIDE, SNAPSHOT_GUIDE], ids=lambda p: p.name)
def test_a_guide_holds_nothing_private(guide: Path) -> None:
    text = guide.read_text(encoding="utf-8")
    assert not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", text)  # no address
    assert "@" not in text  # no email address or handle
    assert "/home/" not in text
    assert "C:\\" not in text
