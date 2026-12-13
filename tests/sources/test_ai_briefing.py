"""The AI Briefing adapter gives the outcome AI Briefing publishes for every consumer case,
carries stories field for field, and only ever reads one file (ADR-003 decision 5).

The cases, the example briefings and the truncated file under ``tests/contracts/`` are
AI Briefing's own, copied unchanged. Offline, with the time passed in.
"""

import io
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from ultra_instinct.sources import ai_briefing
from ultra_instinct.sources.records import ItemKind, Source, SourceResult

CONTRACTS = Path(__file__).resolve().parents[1] / "contracts"
EXAMPLES = CONTRACTS / "daily_briefing_v1"
MANIFEST: dict[str, Any] = json.loads((EXAMPLES / "manifest.json").read_text(encoding="utf-8"))
PUBLISHED: dict[str, Any] = json.loads(
    (CONTRACTS / "daily_briefing_v1_consumer" / "cases.json").read_text(encoding="utf-8")
)
REASONS = {
    ai_briefing.ACCEPTED,
    ai_briefing.MISSING,
    ai_briefing.TOO_LARGE,
    ai_briefing.NOT_JSON,
    ai_briefing.INVALID,
    ai_briefing.STALE,
    ai_briefing.FUTURE,
    ai_briefing.EMPTY,
}


def moment(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


NOON = moment(PUBLISHED["default_now"])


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
        cases.append((entry["file"], f"daily_briefing_v1/{entry['file']}", at, *expected))
    for entry in MANIFEST["invalid"]:
        file = f"daily_briefing_v1/{entry['file']}"
        cases.append((entry["file"], file, at, "omit", "invalid"))
    return cases


CASES = every_case()


def export(tmp_path: Path, data: bytes | None) -> Path:
    """An export directory holding these bytes as ``latest.json``, or no file."""
    directory = tmp_path / "export"
    directory.mkdir()
    if data is not None:
        (directory / ai_briefing.EXPORT_FILE).write_bytes(data)
    return directory


def collected(tmp_path: Path, document: dict[str, Any], now: datetime = NOON) -> SourceResult:
    return ai_briefing.collect(export(tmp_path, json.dumps(document).encode("utf-8")), now)


# --- AI Briefing's published cases ------------------------------------------------------------


def test_the_published_cases_cover_every_reason_but_the_oversized_file() -> None:
    assert len(PUBLISHED["cases"]) == 15
    assert {case["reason"] for case in PUBLISHED["cases"]} == REASONS - {ai_briefing.TOO_LARGE}


@pytest.mark.parametrize(("name", "file", "now", "outcome", "reason"), CASES)
def test_the_acceptance_rule_agrees_with_every_published_case(
    name: str, file: str | None, now: str, outcome: str, reason: str
) -> None:
    verdict = ai_briefing.accept(contents(file), moment(now))
    assert (verdict.outcome, verdict.reason) == (outcome, reason), name
    assert verdict.render == (outcome == "render")


@pytest.mark.parametrize(("name", "file", "now", "outcome", "reason"), CASES)
def test_the_adapter_agrees_with_every_published_case(
    tmp_path: Path, name: str, file: str | None, now: str, outcome: str, reason: str
) -> None:
    result = ai_briefing.collect(export(tmp_path, contents(file)), moment(now))
    assert result.source is Source.AI_BRIEFING
    assert result.available == (outcome == "render"), name
    if result.available:
        assert (result.reason_code, result.reason) == (None, None)
    else:
        # Unavailable, with the published reason, and nothing collected. Not an error.
        assert result.reason_code == reason, name
        assert result.reason == ai_briefing.REASONS[reason]
        assert result.items == ()
        assert result.details == {}


def test_an_oversized_file_is_unavailable(tmp_path: Path) -> None:
    data = b" " * (ai_briefing.MAX_BYTES + 1)
    assert ai_briefing.accept(data, NOON).reason == ai_briefing.TOO_LARGE
    assert ai_briefing.collect(export(tmp_path, data), NOON).reason_code == ai_briefing.TOO_LARGE
    assert ai_briefing.MAX_BYTES == 1_000_000


def test_a_file_of_exactly_the_limit_is_not_too_large(tmp_path: Path) -> None:
    data = b" " * ai_briefing.MAX_BYTES
    assert ai_briefing.collect(export(tmp_path, data), NOON).reason_code == ai_briefing.NOT_JSON


def test_no_more_than_one_byte_past_the_limit_is_read(tmp_path: Path) -> None:
    directory = export(tmp_path, b" " * (ai_briefing.MAX_BYTES * 3))
    data = ai_briefing.read_export(directory)
    assert data is not None
    assert len(data) == ai_briefing.MAX_BYTES + 1


def test_a_file_nested_too_deeply_is_unavailable(tmp_path: Path) -> None:
    data = b"[" * 100_000 + b"]" * 100_000
    assert ai_briefing.collect(export(tmp_path, data), NOON).reason_code == ai_briefing.INVALID


def test_a_truncated_file_is_unavailable(tmp_path: Path) -> None:
    whole = (EXAMPLES / "valid" / "ready_typical.json").read_bytes()
    for size in (0, 1, len(whole) // 3, len(whole) // 2, len(whole) - 2):
        directory = tmp_path / f"cut-{size}"
        directory.mkdir()
        (directory / ai_briefing.EXPORT_FILE).write_bytes(whole[:size])
        result = ai_briefing.collect(directory, NOON)
        assert not result.available, size
        assert result.reason_code == ai_briefing.NOT_JSON, size
    published = contents("daily_briefing_v1_consumer/truncated.json")
    assert ai_briefing.collect(export(tmp_path, published), NOON).reason_code == "not_json"


def test_a_file_that_is_not_utf8_is_unavailable(tmp_path: Path) -> None:
    result = ai_briefing.collect(export(tmp_path, b"\xff\xfe{}"), NOON)
    assert result.reason_code == ai_briefing.NOT_JSON


def test_a_time_zone_that_does_not_exist_is_invalid(tmp_path: Path) -> None:
    document = example("valid/ready_typical.json")
    document["timezone"] = "Mars/Olympus_Mons"
    assert collected(tmp_path, document).reason_code == ai_briefing.INVALID


# --- what is not an error ---------------------------------------------------------------------


def test_a_missing_directory_or_file_is_unavailable_not_an_error(tmp_path: Path) -> None:
    for directory in (tmp_path / "does-not-exist", export(tmp_path, None)):
        result = ai_briefing.collect(directory, NOON)
        assert (result.available, result.reason_code) == (False, ai_briefing.MISSING)


def test_latest_json_being_a_directory_is_unavailable(tmp_path: Path) -> None:
    directory = export(tmp_path, None)
    (directory / ai_briefing.EXPORT_FILE).mkdir()
    assert ai_briefing.collect(directory, NOON).reason_code == ai_briefing.MISSING


def test_an_unconfigured_directory_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(ai_briefing.EXPORT_ENV, raising=False)
    assert ai_briefing.export_directory() is None
    result = ai_briefing.collect(ai_briefing.export_directory(), NOON)
    assert (result.available, result.reason_code) == (False, ai_briefing.NOT_CONFIGURED)
    monkeypatch.setenv(ai_briefing.EXPORT_ENV, str(tmp_path))
    assert ai_briefing.export_directory() == tmp_path


def test_every_reason_has_words_for_the_reader_that_quote_nothing() -> None:
    assert set(ai_briefing.REASONS) == (REASONS - {ai_briefing.ACCEPTED}) | {
        ai_briefing.NOT_CONFIGURED
    }
    for words in ai_briefing.REASONS.values():
        assert words.endswith(".")
        assert len(words) <= 200  # the contract's limit for an unavailable reason


def test_a_refusal_never_quotes_the_file(tmp_path: Path) -> None:
    marker = "Text-From-The-Web-7f3a"
    document = example("valid/ready_typical.json")
    document["stories"][0]["headline"] = marker
    document["stories"][0]["unknown_field"] = marker
    document["local_date"] = "2026-11-18"
    data = json.dumps(document).encode("utf-8")
    verdict = ai_briefing.accept(data, NOON)
    result = ai_briefing.collect(export(tmp_path, data), NOON)
    assert verdict.reason == ai_briefing.INVALID
    assert marker not in verdict.detail
    assert marker not in f"{result.reason_code} {result.reason}"


def test_two_items_sharing_an_identifier_make_the_file_unusable(tmp_path: Path) -> None:
    # The schema cannot say that identifiers are unique, so the file is valid against it.
    document = example("valid/ready_typical.json")
    document["watchlist"][0]["item_id"] = document["stories"][0]["item_id"]
    assert ai_briefing.accept(json.dumps(document).encode("utf-8"), NOON).render
    result = collected(tmp_path, document)
    assert (result.available, result.reason_code) == (False, ai_briefing.INVALID)


# --- stories are carried field for field ------------------------------------------------------

AVAILABLE = [e["file"] for e in MANIFEST["valid"] if example(e["file"])["status"] != "empty"]


@pytest.mark.parametrize("file", AVAILABLE)
def test_stories_and_watch_items_are_carried_field_for_field(tmp_path: Path, file: str) -> None:
    document = example(file)
    result = ai_briefing.collect(export(tmp_path, (EXAMPLES / file).read_bytes()), NOON)
    assert result.available
    stories = [item for item in result.items if item.kind is ItemKind.STORY]
    watched = [item for item in result.items if item.kind is ItemKind.WATCH_ITEM]
    # Every one, in AI Briefing's order, stories first, with nothing added or dropped.
    assert [dict(item.fields) for item in stories] == document["stories"]
    assert [dict(item.fields) for item in watched] == document["watchlist"]
    assert list(result.items) == stories + watched
    for item in result.items:
        assert item.source is Source.AI_BRIEFING
        assert item.item_id == item.fields["item_id"]


@pytest.mark.parametrize("file", AVAILABLE)
def test_references_are_the_addresses_the_briefing_gives(tmp_path: Path, file: str) -> None:
    document = example(file)
    result = ai_briefing.collect(export(tmp_path, (EXAMPLES / file).read_bytes()), NOON)
    by_id = {item.item_id: item for item in result.items}
    for story in document["stories"]:
        found = [(r.label, r.url) for r in by_id[story["item_id"]].references]
        assert found == [(e["title"], e["url"]) for e in story["evidence"]]
    for entry in document["watchlist"]:
        found = [(r.label, r.url) for r in by_id[entry["item_id"]].references]
        assert found == [(entry["headline"], entry["url"])]


@pytest.mark.parametrize("file", AVAILABLE)
def test_the_briefings_own_status_reasons_and_concept_note_are_kept(
    tmp_path: Path, file: str
) -> None:
    document = example(file)
    result = ai_briefing.collect(export(tmp_path, (EXAMPLES / file).read_bytes()), NOON)
    assert result.details["briefing_id"] == document["briefing_id"]
    assert result.details["briefing_status"] == document["status"]
    assert list(result.details["degraded_reasons"]) == document["degraded_reasons"]
    assert result.details.get("concept_note") == document.get("concept_note")


def test_text_that_looks_like_markup_or_instructions_is_carried_unchanged(tmp_path: Path) -> None:
    file = "valid/ready_text_with_markup.json"
    document = example(file)
    result = ai_briefing.collect(export(tmp_path, (EXAMPLES / file).read_bytes()), NOON)
    # The adapter does not clean, escape or judge text. Later stages do.
    assert dict(result.items[0].fields) == document["stories"][0]
    assert "<" in json.dumps([dict(item.fields) for item in result.items])


def test_a_degraded_briefing_is_available(tmp_path: Path) -> None:
    result = ai_briefing.collect(
        export(tmp_path, (EXAMPLES / "valid" / "degraded.json").read_bytes()), NOON
    )
    assert result.available
    assert result.details["briefing_status"] == "degraded"
    assert result.details["degraded_reasons"]


# --- the adapter reads one file and writes nothing --------------------------------------------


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


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """Every file opened while the test runs, with the mode it was opened in."""
    seen: list[tuple[str, str]] = []
    real = io.open

    def spy(file: Any, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        seen.append((os.fspath(file) if not isinstance(file, int) else str(file), mode))
        return real(file, mode, *args, **kwargs)

    monkeypatch.setattr(io, "open", spy)
    return seen


def test_the_adapter_reads_only_latest_json_and_writes_nothing(
    tmp_path: Path, opened: list[tuple[str, str]]
) -> None:
    today = (EXAMPLES / "valid" / "ready_typical.json").read_bytes()
    directory = export(tmp_path, today)
    (directory / "archive").mkdir()
    (directory / "archive" / "b-2026-11-19-1.json").write_bytes(today)
    (directory / "ai_briefing.sqlite3").write_bytes(b"not for consumers")
    before = snapshot(directory)
    opened.clear()

    result = ai_briefing.collect(directory, NOON)

    assert result.available
    inside = [(Path(name), mode) for name, mode in opened if Path(name).is_relative_to(directory)]
    assert inside == [(directory / "latest.json", "rb")]
    assert snapshot(directory) == before
    assert sorted(p.name for p in directory.iterdir()) == [
        "ai_briefing.sqlite3",
        "archive",
        "latest.json",
    ]


def test_the_archive_is_never_used_in_place_of_a_missing_file(
    tmp_path: Path, opened: list[tuple[str, str]]
) -> None:
    # A perfectly good briefing for today sits in the archive. It is for audit.
    directory = export(tmp_path, None)
    (directory / "archive").mkdir()
    archived = directory / "archive" / "b-2026-11-19-1.json"
    archived.write_bytes((EXAMPLES / "valid" / "ready_typical.json").read_bytes())
    before = snapshot(directory)
    opened.clear()

    result = ai_briefing.collect(directory, NOON)

    assert (result.available, result.reason_code) == (False, ai_briefing.MISSING)
    assert str(archived) not in [name for name, _mode in opened]
    assert snapshot(directory) == before


@pytest.mark.parametrize(
    "data",
    [None, b"", b"{", b" " * (ai_briefing.MAX_BYTES + 1)],
    ids=["missing", "empty file", "cut off", "too large"],
)
def test_nothing_is_written_when_the_source_is_unavailable(
    tmp_path: Path, data: bytes | None
) -> None:
    directory = export(tmp_path, data)
    before = snapshot(directory)
    assert not ai_briefing.collect(directory, NOON).available
    assert snapshot(directory) == before
    assert len(list(directory.iterdir())) == (0 if data is None else 1)
