"""Building ``integrated_briefing.v1`` from what a run collected (ADR-003 decisions 3 and
5, ADR-002).

Everything here is code deciding what the reader sees. No model is involved: synthesis
notes arrive already written and already checked, and are only placed.

**What is shown is copied, not rewritten.** AI Briefing's stories and watch list are
carried through field for field and in its order. A calendar event and a purchase are
reduced to the fields the contract has, unchanged.

**A quarantined item is replaced by a notice.** The notice gives the item's identifier,
its source and its position in that source's list. The item's text and its links are
nowhere in the document, and a note may not cite it. The contract has room for fifty
notices. When more items than that are held back, every one of them is still left out,
the first fifty are listed, and the reason given to the reader states the full number.

**Every link is a field of a collected item.** This module writes no address of its own,
and checks before returning that each one in the document was collected.

Status:

- ``empty`` when there is nothing to show: no item in any section and no notice. That
  includes every source being unavailable. A consumer omits an empty briefing.
- ``degraded`` when something is shown but a source was unavailable, an item was held
  back, or the caller gives a reason (synthesis could not run, for example). Each reason
  is a sentence for the reader.
- ``ready`` otherwise.
"""

from collections.abc import Collection, Mapping, Sequence
from datetime import UTC, date, datetime
from typing import Any

from ultra_instinct.sources.records import Item, ItemKind, Source, SourceResult

SCHEMA_VERSION = "integrated_briefing.v1"
CADENCE = "daily"
# The order of the sections, and the name a reason gives each source.
SECTIONS: tuple[tuple[Source, str], ...] = (
    (Source.CALENDAR, "Calendar"),
    (Source.AI_BRIEFING, "AI Briefing"),
    (Source.PURCHASES, "Purchases"),
)
# What a notice calls each kind of item.
_KIND_NAMES = {
    ItemKind.EVENT: "Calendar event",
    ItemKind.STORY: "AI Briefing story",
    ItemKind.WATCH_ITEM: "AI Briefing watch list item",
    ItemKind.PURCHASE: "Purchase",
}
_EVENT_FIELDS = ("item_id", "title", "start", "end", "all_day", "calendar_label")
_PURCHASE_FIELDS = ("item_id", "name", "priority", "quantity_to_buy", "line_total", "planned_month")
_NOTE_FIELDS = ("note_id", "kind", "text", "cites")
_REASON_LIMIT = 200  # the contract's limit for one reason
_REASONS_LIMIT = 10
_NOTICES_LIMIT = 50  # the contract's limit for quarantine notices

ItemKey = tuple[Source, str]


class ComposeError(ValueError):
    """The briefing cannot be built from what was given. The message holds no item text."""


def briefing_identifier(local_date: date, attempt: int) -> str:
    """The identifier of the briefing an attempt at a day's run produces."""
    if attempt < 1:
        raise ValueError("an attempt is numbered from 1")
    return f"ui-{local_date.isoformat()}-{CADENCE}-{attempt}"


def _instant(moment: datetime) -> str:
    if moment.tzinfo is None:
        raise ValueError("the generation time must have a time zone")
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _copy(value: Any) -> Any:
    """A plain, independent copy of JSON-like data."""
    if isinstance(value, Mapping):
        return {key: _copy(inner) for key, inner in value.items()}
    if isinstance(value, list | tuple):
        return [_copy(inner) for inner in value]
    return value


def _only(fields: Mapping[str, Any], names: Sequence[str]) -> dict[str, Any]:
    return {name: _copy(fields[name]) for name in names if name in fields}


def _capped(text: str) -> str:
    return text if len(text) <= _REASON_LIMIT else text[: _REASON_LIMIT - 1] + "…"


def _notices(items: Sequence[Item], held: Collection[ItemKey]) -> list[dict[str, Any]]:
    """A notice for each held item, labelled by its place among its own kind."""
    notices = []
    for kind, name in _KIND_NAMES.items():
        of_kind = [item for item in items if item.kind is kind]
        for position, item in enumerate(of_kind, start=1):
            if (item.source, item.item_id) in held:
                notices.append(
                    {
                        "item_id": item.item_id,
                        "source": item.source.value,
                        "label": f"{name} {position} of {len(of_kind)} was held back by screening.",
                    }
                )
    return notices


def _section(result: SourceResult, shown: Sequence[Item]) -> dict[str, Any]:
    source = result.source
    lists: dict[str, list[Any]]
    if source is Source.CALENDAR:
        lists = {"events": [_only(item.fields, _EVENT_FIELDS) for item in shown]}
    elif source is Source.AI_BRIEFING:
        lists = {
            "stories": [_copy(item.fields) for item in shown if item.kind is ItemKind.STORY],
            "watchlist": [_copy(item.fields) for item in shown if item.kind is ItemKind.WATCH_ITEM],
        }
    else:
        lists = {"items": [_only(item.fields, _PURCHASE_FIELDS) for item in shown]}
    if not result.available:
        reason = result.reason or "The source could not be read."
        return {"source_status": "unavailable", "unavailable_reason": _capped(reason), **lists}
    section: dict[str, Any] = {"source_status": "available"}
    details = result.details
    if source is Source.AI_BRIEFING:
        section["briefing_id"] = details["briefing_id"]
        section["briefing_status"] = details["briefing_status"]
        if details.get("degraded_reasons"):
            section["degraded_reasons"] = list(details["degraded_reasons"])
        section.update(lists)
        # The concept note belongs to one story. If that story is not shown, neither is it.
        note = details.get("concept_note")
        shown_stories = {story["item_id"] for story in lists["stories"]}
        if note is not None and note.get("related_item_id") in shown_stories:
            section["concept_note"] = _copy(note)
        return section
    section.update(lists)
    if source is Source.PURCHASES:
        for name in ("total_to_buy", "total_is_lower_bound"):
            if name in details:
                section[name] = _copy(details[name])
    return section


def _placed_notes(
    notes: Sequence[Mapping[str, Any]], shown: Sequence[Item]
) -> list[dict[str, Any]]:
    """The notes as the contract has them, each citing only items that are shown."""
    count: dict[str, int] = {}
    for item in shown:
        count[item.item_id] = count.get(item.item_id, 0) + 1
    placed = []
    for note in notes:
        missing = [name for name in _NOTE_FIELDS if name not in note]
        if missing:
            raise ComposeError(f"a synthesis note lacks {', '.join(missing)}")
        cites = list(note["cites"])
        if any(not isinstance(cite, str) or count.get(cite, 0) == 0 for cite in cites):
            raise ComposeError("a synthesis note cites an item that is not shown in the briefing")
        if any(count[cite] > 1 for cite in cites):
            raise ComposeError("a synthesis note cites an identifier that two shown items share")
        placed.append(
            {
                "note_id": note["note_id"],
                "kind": note["kind"],
                "text": note["text"],
                "cites": cites,
                "written_by": "model",
            }
        )
    return placed


def _addresses(value: Any) -> list[str]:
    """Every value held under a ``url`` key, at any depth."""
    if isinstance(value, Mapping):
        found = [inner for key, inner in value.items() if key == "url" and isinstance(inner, str)]
        return found + [address for inner in value.values() for address in _addresses(inner)]
    if isinstance(value, list):
        return [address for inner in value for address in _addresses(inner)]
    return []


def compose(
    *,
    briefing_id: str,
    local_date: date,
    timezone: str,
    generated_at: datetime,
    results: Sequence[SourceResult],
    quarantined: Collection[ItemKey] = (),
    notes: Sequence[Mapping[str, Any]] = (),
    reasons: Sequence[str] = (),
) -> dict[str, Any]:
    """The integrated briefing for one day, as the document to export.

    ``results`` is one result for each of the three sources, in any order. ``quarantined``
    names the items screening held back, each by source and identifier. ``notes`` are
    synthesis notes that have already passed the output rules. ``reasons`` are further
    sentences for the reader about what was skipped; a caller writes them, and they must
    not quote a source.

    The document is not validated here: :func:`ultra_instinct.briefing.export.export`
    does that, and refuses to write one that is not valid.
    """
    by_source = {result.source: result for result in results}
    if len(by_source) != len(results) or set(by_source) != {source for source, _ in SECTIONS}:
        raise ComposeError("one result is needed for each of the three sources")
    held = set(quarantined)

    sections: dict[str, Any] = {}
    shown_items: list[Item] = []
    notices: list[dict[str, Any]] = []
    why: list[str] = []
    for source, name in SECTIONS:
        result = by_source[source]
        shown = [item for item in result.items if (source, item.item_id) not in held]
        sections[source.value] = _section(result, shown)
        shown_items += shown
        notices += _notices(result.items, held)
        if not result.available:
            why.append(_capped(f"{name}: {sections[source.value]['unavailable_reason']}"))
    if notices:
        held_back = len(notices)
        count = "one item" if held_back == 1 else f"{held_back} items"
        if held_back > _NOTICES_LIMIT:
            notices = notices[:_NOTICES_LIMIT]
            why.append(f"Screening held back {count}; the first {_NOTICES_LIMIT} are listed.")
        else:
            why.append(f"Screening held back {count}.")
    why += [_capped(reason) for reason in reasons]

    placed = _placed_notes(notes, shown_items)
    if not shown_items and not notices:
        status, why, placed = "empty", [], []
    elif why:
        status = "degraded"
    else:
        status = "ready"

    document = {
        "schema_version": SCHEMA_VERSION,
        "briefing_id": briefing_id,
        "cadence": CADENCE,
        "local_date": local_date.isoformat(),
        "timezone": timezone,
        "generated_at": _instant(generated_at),
        "status": status,
        "degraded_reasons": why[:_REASONS_LIMIT],
        "sections": sections,
        "synthesis_notes": placed,
        "quarantine_notices": notices,
    }
    collected = {
        reference.url
        for result in results
        for item in result.items
        for reference in item.references
    }
    if any(address not in collected for address in _addresses(document)):
        raise ComposeError("the briefing holds a link that no collected item has")
    return document
