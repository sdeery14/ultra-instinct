"""The record every source produces, and what a source returns for a run.

An item is one thing a source reported: a story, an event, a purchase. It has an
identifier, the source it came from, the fields that source provides, and the references
a reader can follow. Every later stage works on these records, whichever source they are
from.

**An item's text is untrusted.** It came from the web, from an invitation anyone can
send, or from a model. A record carries it; nothing here acts on it.

**References are the only links.** A link shown to the reader comes from a reference of a
collected item and from nowhere else (ADR-002), so a reference refuses anything that is
not a plain ``http`` or ``https`` address when it is made.

**An unavailable source is not an error.** A source that is missing, stale or invalid
returns a result that says so, with a reason; the run goes on and the briefing is degraded
(ADR-001 decision 3).
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import Any

# The same test the contract schemas apply to an address.
WEB_URL = re.compile(r'^https?://[^\s<>"]+$')
_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_CODE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


class Source(StrEnum):
    """The sources, named as the contract and the prompt field allow-list name them."""

    AI_BRIEFING = "ai_briefing"
    CALENDAR = "calendar"
    PURCHASES = "purchases"


class ItemKind(StrEnum):
    STORY = "story"
    WATCH_ITEM = "watch_item"
    EVENT = "event"
    PURCHASE = "purchase"


@dataclass(frozen=True)
class Reference:
    """Where an item's statement came from: a label and a plain web address."""

    label: str
    url: str

    def __post_init__(self) -> None:
        if not WEB_URL.fullmatch(self.url):
            # The address is not repeated: it is untrusted text.
            raise ValueError("a reference must be an http or https address")


@dataclass(frozen=True)
class Item:
    """One thing a source reported.

    ``fields`` holds what the source provides, under the source's own field names and
    unchanged. Which of them may enter a prompt is decided by the allow-list in
    ``config/``, not here.
    """

    item_id: str
    source: Source
    kind: ItemKind
    fields: Mapping[str, Any]
    references: tuple[Reference, ...] = ()

    def __post_init__(self) -> None:
        if not _IDENTIFIER.fullmatch(self.item_id):
            raise ValueError("an item identifier is letters, digits, '.', '_' and '-'")
        object.__setattr__(self, "fields", MappingProxyType(dict(self.fields)))


@dataclass(frozen=True)
class SourceResult:
    """What one source returned for a run.

    Available: ``items`` in the source's own order, and ``details`` for what the source
    says about the whole (its own status and reasons, for example).

    Unavailable: no items, a short ``reason_code`` for the ledger and the logs, and a
    ``reason`` written for the reader. Neither quotes the source.
    """

    source: Source
    available: bool
    items: tuple[Item, ...] = ()
    details: Mapping[str, Any] = field(default_factory=dict)
    reason_code: str | None = None
    reason: str | None = None

    def __post_init__(self) -> None:
        if self.available:
            if self.reason_code is not None or self.reason is not None:
                raise ValueError("an available source has no reason")
        else:
            if self.items or self.details:
                raise ValueError("an unavailable source has no items")
            if self.reason_code is None or not _CODE.fullmatch(self.reason_code):
                raise ValueError("an unavailable source needs a short reason code")
            if not self.reason:
                raise ValueError("an unavailable source needs a reason for the reader")
        if any(item.source is not self.source for item in self.items):
            raise ValueError("a source returns only its own items")
        identifiers = [item.item_id for item in self.items]
        if len(set(identifiers)) != len(identifiers):
            raise ValueError("a source's item identifiers are unique")
        object.__setattr__(self, "details", MappingProxyType(dict(self.details)))


def unavailable(source: Source, reason_code: str, reason: str) -> SourceResult:
    return SourceResult(source, available=False, reason_code=reason_code, reason=reason)
