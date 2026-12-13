"""The record every source produces: an identifier, its source, its fields and references."""

import dataclasses
from typing import Any

import pytest

from ultra_instinct.settings import ITEM_SOURCES, KNOWN_PROMPT_FIELDS
from ultra_instinct.sources.records import (
    Item,
    ItemKind,
    Reference,
    Source,
    SourceResult,
    unavailable,
)


def item(item_id: str = "a1", source: Source = Source.AI_BRIEFING, **fields: Any) -> Item:
    return Item(item_id, source, ItemKind.STORY, {"item_id": item_id, **fields})


def test_an_item_has_an_identifier_a_source_fields_and_references() -> None:
    reference = Reference("Original announcement", "https://example.org/announcement")
    made = Item("a1", Source.AI_BRIEFING, ItemKind.STORY, {"headline": "An example"}, (reference,))
    assert (made.item_id, made.source, made.kind) == ("a1", Source.AI_BRIEFING, ItemKind.STORY)
    assert dict(made.fields) == {"headline": "An example"}
    assert made.references == (reference,)
    assert item().references == ()


def test_the_sources_are_the_ones_the_allow_list_names() -> None:
    assert {source.value for source in Source} == set(ITEM_SOURCES)
    assert {source.value for source in Source} <= set(KNOWN_PROMPT_FIELDS)


def test_a_record_cannot_be_changed_after_it_is_made() -> None:
    fields = {"headline": "An example"}
    made = Item("a1", Source.AI_BRIEFING, ItemKind.STORY, fields)
    with pytest.raises(dataclasses.FrozenInstanceError):
        made.item_id = "a2"  # type: ignore[misc]
    with pytest.raises(TypeError):
        made.fields["headline"] = "Changed"  # type: ignore[index]
    # Nor through the mapping it was made from.
    fields["headline"] = "Changed"
    assert made.fields["headline"] == "An example"
    result = SourceResult(Source.AI_BRIEFING, available=True, items=(made,), details={"a": 1})
    with pytest.raises(TypeError):
        result.details["a"] = 2  # type: ignore[index]


@pytest.mark.parametrize(
    "item_id", ["", " a1", "a 1", "-a1", "a/1", "a1\n", "a" * 65, "<a1>", "../a1"]
)
def test_an_identifier_that_is_not_one_is_refused(item_id: str) -> None:
    with pytest.raises(ValueError, match="identifier"):
        item(item_id)


@pytest.mark.parametrize("item_id", ["a1", "i4", "c-12", "p_3", "e1.2", "A" * 64])
def test_an_identifier_is_letters_digits_and_a_few_marks(item_id: str) -> None:
    assert item(item_id).item_id == item_id


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "file:///etc/passwd",
        "data:text/html,<script>x</script>",
        "ftp://example.org/file",
        "//example.org/path",
        "example.org/path",
        "",
        " https://example.org/",
        "https://example.org/a b",
        'https://example.org/"><script>',
        "https://example.org/\nhttps://example.net/",
        "HTTPS://example.org/",
    ],
)
def test_a_reference_is_a_plain_web_address_or_it_is_refused(url: str) -> None:
    with pytest.raises(ValueError, match="http or https") as caught:
        Reference("A label", url)
    # The address is untrusted text and is not repeated.
    assert not url or url not in str(caught.value)


@pytest.mark.parametrize(
    "url", ["https://example.org/a?b=c&d=e#f", "http://example.net/", "https://example.com"]
)
def test_an_http_or_https_address_is_a_reference(url: str) -> None:
    assert Reference("A label", url).url == url


def test_an_available_source_returns_its_items_in_order() -> None:
    items = (item("a1"), item("a2"), item("a3"))
    result = SourceResult(Source.AI_BRIEFING, available=True, items=items)
    assert result.items == items
    assert (result.reason_code, result.reason) == (None, None)
    # A source with nothing to report today is available and empty.
    assert SourceResult(Source.CALENDAR, available=True).items == ()


def test_an_unavailable_source_has_a_reason_and_no_items() -> None:
    result = unavailable(Source.CALENDAR, "stale", "No calendar snapshot for today.")
    assert (result.available, result.items, dict(result.details)) == (False, (), {})
    assert (result.reason_code, result.reason) == ("stale", "No calendar snapshot for today.")


@pytest.mark.parametrize(
    "changes",
    [
        {"available": False},  # no reason at all
        {"available": False, "reason_code": "stale"},  # nothing for the reader
        {"available": False, "reason": "No snapshot."},  # no code
        {"available": False, "reason_code": "Not A Code", "reason": "No snapshot."},
        {"available": False, "reason_code": "stale", "reason": ""},
        {"available": False, "reason_code": "stale", "reason": "x", "items": (item(),)},
        {"available": False, "reason_code": "stale", "reason": "x", "details": {"a": 1}},
        {"available": True, "reason_code": "stale"},
        {"available": True, "reason": "No snapshot."},
        {"available": True, "items": (item("a1"), item("a1"))},  # the same identifier twice
        {"available": True, "items": (item("c1", Source.CALENDAR),)},  # another source's item
    ],
)
def test_a_result_that_contradicts_itself_is_refused(changes: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match=r"source|reason|identifiers"):
        SourceResult(Source.AI_BRIEFING, **changes)
