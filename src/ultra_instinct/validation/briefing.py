"""Two rules on a composed briefing (ADR-002, ADR-003 decision 3).

1. **Citations.** A synthesis note may cite only items that are shown in the briefing,
   and an identifier it cites must name exactly one of them. A note cannot rest on an
   item that was held back, was never collected, or cannot be told from another.
2. **Links.** Every address in the briefing is one a collected item gave. Nothing else
   writes a link: not a model, and not the code that builds the briefing.

Rules only. The code that builds the briefing calls them and decides what to do when one
is broken. An answer here is a fixed code or a place in the document, never the text
found there: the text is untrusted, and errors go to logs.
"""

from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence

NOT_SHOWN = "not_shown"
SHARED_IDENTIFIER = "shared_identifier"

# What each citation code means. Fixed words: nothing from a note is added.
REASONS = {
    NOT_SHOWN: "a synthesis note cites an item that is not shown in the briefing",
    SHARED_IDENTIFIER: "a synthesis note cites an identifier that two shown items share",
}


def citation_problem(cites: Sequence[object], shown_item_ids: Iterable[str]) -> str | None:
    """Why a note's citations are not acceptable, as a code, or ``None`` when they are.

    ``shown_item_ids`` is the identifier of every item shown in the briefing, once for
    each item, so that an identifier two items share is seen to be shared.
    """
    shown = Counter(shown_item_ids)
    counts = [shown[cite] if isinstance(cite, str) else 0 for cite in cites]
    if any(count == 0 for count in counts):
        return NOT_SHOWN
    if any(count > 1 for count in counts):
        return SHARED_IDENTIFIER
    return None


def uncollected_links(document: object, collected: Collection[str]) -> tuple[str, ...]:
    """Where the document holds an address that no collected item gave.

    An address is any text held under a ``url`` key, at any depth: that is the only place
    the briefing contract puts one. Each answer is a place such as
    ``sections/ai_briefing/watchlist/0/url``. Empty means every address was collected.
    """
    found: list[str] = []

    def look(value: object, place: tuple[str, ...]) -> None:
        if isinstance(value, Mapping):
            for key, inner in value.items():
                here = (*place, str(key))
                if key == "url" and isinstance(inner, str):
                    if inner not in collected:
                        found.append("/".join(here))
                else:
                    look(inner, here)
        elif isinstance(value, list | tuple):
            for index, inner in enumerate(value):
                look(inner, (*place, str(index)))

    look(document, ())
    return tuple(found)
