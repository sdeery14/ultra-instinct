"""Preprocessing: what an item looks like before anything screens it or shows it to a
model (RFC sections 5.1 and 6.2, ADR-002).

For each item: keep only the allow-listed fields, put text into one Unicode form, remove
control and invisible characters, and cut it at a cap. These are pure functions over
item records. They read no file and no clock, and they change nothing they are given.

The result is the prompt-side view of an item, and only that. The briefing still shows
the item as it was collected, from the record the adapter made; a reference never enters
a prompt, so the view carries none.

**This is hygiene, not a defence.** It removes ways of hiding text from a reader or
slipping it past a screen. It does not make an item's text safe, and the text is still
untrusted afterwards.

What it does to text, in order:

1. Line breaks, tabs and every kind of space become a plain space.
2. Control characters, format characters (zero-width and bidirectional controls, tag
   characters), private-use, unassigned and surrogate code points are removed. So are
   variation selectors and the filler characters that render as nothing.
3. The text is put into compatibility form (NFKC): full-width letters become plain ones,
   ligatures become their letters.
4. Runs of spaces become one, and the ends are trimmed.
5. The text is cut at the cap for its field, counted in characters.

Steps 1 to 4 repeat until nothing changes, so preprocessing a result again gives the same
result.

Three costs, all accepted, because this view is read by a screen and a model and never
shown to the reader:

- the zero-width joiners that Persian and some Indic and emoji sequences use are removed
  with the other format characters;
- compatibility form rewrites a few symbols: a one-character fraction or ellipsis becomes
  several plain characters;
- it also turns the full-width punctuation of Chinese and Japanese text into the plain
  form, as it does full-width letters.
"""

import unicodedata
from collections.abc import Collection, Iterable, Mapping
from typing import Any

from ultra_instinct.settings import PromptFields
from ultra_instinct.sources.records import Item

# The most a field's text may hold, in characters. The first five are the limits the
# contracts give the same fields; any other text field is an identifier, a label or a
# date and gets the last.
CAPS: Mapping[str, int] = {
    "headline": 200,
    "summary": 800,
    "why_it_matters": 600,
    "title": 300,
    "name": 200,
}
DEFAULT_CAP = 100

# Removed outright: control, format, surrogate, private-use and unassigned.
_REMOVED_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Co", "Cn"})
# Invisible characters that are not in those categories.
_ALSO_REMOVED = frozenset(
    {
        0x034F,  # combining grapheme joiner
        0x115F,  # Hangul fillers
        0x1160,
        0x3164,
        0xFFA0,
        0x2800,  # braille blank
        *range(0x180B, 0x1810),  # Mongolian variation selectors
        *range(0xFE00, 0xFE10),  # variation selectors
        *range(0xE0100, 0xE01F0),  # variation selectors supplement
    }
)
# Controls that separate words or lines, and so become a space instead of vanishing.
_SPACING_CONTROLS = frozenset({0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x1C, 0x1D, 0x1E, 0x1F, 0x85})


def _pass(text: str) -> str:
    kept = []
    for character in text:
        code, category = ord(character), unicodedata.category(character)
        if category[0] == "Z" or code in _SPACING_CONTROLS:
            kept.append(" ")
        elif category not in _REMOVED_CATEGORIES and code not in _ALSO_REMOVED:
            kept.append(character)
    normalised = unicodedata.normalize("NFKC", "".join(kept))
    # Runs of spaces become one, and the ends are trimmed.
    return " ".join(part for part in normalised.split(" ") if part)


def clean_text(text: str, cap: int) -> str:
    """The text in one form, with nothing invisible in it, cut at ``cap`` characters."""
    if cap < 1:
        raise ValueError("a cap is at least one character")
    # Compatibility form can itself produce a space or bring two characters together, so
    # the pass repeats until it changes nothing. Two or three passes are the most it takes.
    for _ in range(10):
        cleaned = _pass(text)
        if cleaned == text:
            break
        text = cleaned
    return text[:cap].rstrip(" ")


def _value(name: str, value: Any, *, nested: bool = False) -> Any:
    # bool before int: True is an int.
    if isinstance(value, bool | int):
        return value
    if isinstance(value, str):
        return clean_text(value, CAPS.get(name, DEFAULT_CAP))
    if isinstance(value, Mapping) and not nested:
        # One level, for an amount of money: its figures and its currency.
        return {
            clean_text(str(key), DEFAULT_CAP): _value(str(key), inner, nested=True)
            for key, inner in value.items()
        }
    # A list, a float, nothing at all, or something deeper: no adapter produces one in an
    # allowed field, so it is a fault here and not something to pass on. The value is not
    # repeated.
    raise TypeError(f"field {name!r} holds a value of a kind that cannot enter a prompt")


def keep_allowed(fields: Mapping[str, Any], allowed: Collection[str]) -> dict[str, Any]:
    """Only the allowed fields, in the allow-list's order, with their text cleaned.

    A field outside ``allowed`` never survives, whatever it holds. An allowed field the
    mapping does not have is simply absent.
    """
    return {name: _value(name, fields[name]) for name in allowed if name in fields}


def preprocess_item(item: Item, allowed: Collection[str]) -> Item:
    """The prompt-side view of an item: its allowed fields, cleaned and capped, and no
    references. The item itself is not changed."""
    if "item_id" not in allowed:
        raise ValueError("the allowed fields must include item_id")
    fields = keep_allowed(item.fields, allowed)
    # A note cites an item by this, so it is the record's own identifier, always.
    fields["item_id"] = item.item_id
    return Item(item_id=item.item_id, source=item.source, kind=item.kind, fields=fields)


def preprocess(items: Iterable[Item], prompt_fields: PromptFields) -> tuple[Item, ...]:
    """Every item's prompt-side view, in the order given, by its own source's allow-list."""
    return tuple(
        preprocess_item(item, prompt_fields.for_source(item.source.value)) for item in items
    )
