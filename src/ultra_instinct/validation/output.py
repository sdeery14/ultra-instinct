"""Whether a synthesis model's output may be used (RFC v0.2 section 5.3, ADR-002).

Model output is untrusted text. Nothing uses it until :func:`check_output` returns no
rejection. The rules:

1. **schema**: the output is valid against ``synthesis_output.v1``. That already means
   every note is typed as an observation, an inference or a recommendation, cites at
   least one item, and has no field the schema does not name.
2. **unknown_item**: every identifier a note cites is one of the items the model was
   given. A note cannot rest on something that was held back or never collected.
3. **control_character**: a note's text has no control or invisible formatting
   characters, which could hide what follows from a reader or from rule 4.
4. **link**: a note's text contains nothing that resembles a link: a web address, a bare
   domain, an email address, an address written with a scheme, an IP address, or a
   domain with its dots disguised. The model writes no links; a link shown to the reader
   comes from a collected item (ADR-002).

Rule 4 is deliberately strict and will reject some innocent text, such as a file name or
two sentences with no space after the full stop. A rejected note costs a sentence; a link
written by a model could cost much more.

A rejection names the rule and where it applied. It never repeats the output: the text
is untrusted, and logs and records hold decisions, not text.

These rules do not make model output safe to act on. They bound what it can contain.
"""

import re
import unicodedata
from collections.abc import Collection
from dataclasses import dataclass

from ultra_instinct.contracts import contract_validator, load_schema

SCHEMA_NAME = "synthesis_output.v1"

SCHEMA = "schema"
UNKNOWN_ITEM = "unknown_item"
CONTROL_CHARACTER = "control_character"
LINK = "link"

# What each rule's rejection means. Fixed words: nothing from the output is added.
REASONS = {
    SCHEMA: "the output does not follow synthesis_output.v1",
    UNKNOWN_ITEM: "a note cites an item the model was not given",
    CONTROL_CHARACTER: "a note's text contains a control or invisible character",
    LINK: "a note's text contains something that resembles a link",
}


@dataclass(frozen=True)
class Rejection:
    """One reason the output is not accepted: the rule, and where it applied.

    ``where`` is a location such as ``notes/2/text``, made of the schema's own field
    names and positions. ``detail`` is a JSON Schema keyword for the schema rule and
    otherwise empty.
    """

    rule: str
    where: str
    detail: str = ""

    @property
    def reason(self) -> str:
        extra = f" ({self.detail})" if self.detail else ""
        return f"{self.where or 'the output'}: {REASONS[self.rule]}{extra}"


# Full stops that a browser treats as the dot in a domain name.
_DOTS = {0x3002: ".", 0xFF0E: ".", 0xFF61: "."}

_LINK_SHAPES = (
    # A scheme and an authority, whatever the scheme.
    re.compile(r"://"),
    # Schemes that need no slashes to act as a link.
    re.compile(r"\b(?:https?|ftp|file|mailto|javascript|vbscript|data|tel|sms)\s*:"),
    re.compile(r"\bhxxps?\b"),
    re.compile(r"\bwww\d*\."),
    # An IPv4 address. Punctuation may stand on either side of it: a full stop, an
    # ellipsis, an underscore or other emphasis marks do not hide it. A letter or a digit
    # may not, and nor may a further number joined by a dot: five numbers joined by dots
    # are a version, not an address.
    re.compile(r"(?<![^\W_])(?<!\d\.)\d{1,3}(?:\.\d{1,3}){3}(?![^\W_]|\.\d)"),
    # An IPv6 address in brackets, as it appears in a web address.
    re.compile(r"\[[0-9a-f:]{2,}\]"),
    # A dot written so that it does not look like one.
    re.compile(r"\[\s*(?:\.|dot)\s*\]|\(\s*(?:\.|dot)\s*\)|\{\s*(?:\.|dot)\s*\}"),
    # Markdown's link and image syntax.
    re.compile(r"\]\s*\("),
)

# These two are matched against the text's outline (see `_outline`), in which every
# character a domain label could hold is an "a" or, for a digit, a "0".
_OUTLINE_SHAPES = (
    # An email address.
    re.compile(r"[a0_.+-]+@[a0_-]+(?:\.[a0_-]+)+"),
    # A bare domain: labels joined by dots, ending in two or more letters. It also
    # catches a file name, and a sentence that runs into the next one without a space.
    # A dot or an underscore may come straight before it: neither an ellipsis nor
    # emphasis marks hide the domain after them.
    re.compile(r"(?<![a0])(?:[a0](?:[a0_-]*[a0])?\.)+a{2,}"),
)


def _outline(plain: str) -> str:
    """The text with each character a domain label could hold as ``a``, or ``0`` for a
    digit.

    A domain name can be written in any script, and a label can hold combining marks,
    symbols and pictographs as well as letters. So the outline does not list what a label
    may hold. It takes every character outside ASCII to be part of one, unless it is a
    space. ASCII letters and digits are treated the same way; ASCII punctuation is left as
    it is.

    The cost is that punctuation outside ASCII counts as a letter: a dash or a quotation
    mark written straight after a full stop, with letters after it, reads as a domain.
    """
    outline = []
    for character in plain:
        category = unicodedata.category(character)
        if category[0] == "N":
            outline.append("0")
        elif category[0] == "L" or (not character.isascii() and category[0] != "Z"):
            outline.append("a")
        else:
            outline.append(character)
    return "".join(outline)


def resembles_a_link(text: str) -> bool:
    """True when the text contains anything shaped like an address.

    The text is first put into its compatibility form, so full-width letters and
    punctuation are judged as the plain ones they stand for. Addresses that can be
    written in any script are then looked for in the text's outline.
    """
    plain = unicodedata.normalize("NFKC", text).translate(_DOTS).casefold()
    if any(shape.search(plain) for shape in _LINK_SHAPES):
        return True
    outline = _outline(plain)
    return any(shape.search(outline) for shape in _OUTLINE_SHAPES)


def has_control_characters(text: str) -> bool:
    """True when the text has a control, formatting, private-use or unassigned character.

    A note is a few sentences of plain text. A zero-width or direction-changing
    character has no place in it and can make text read differently from what it is.
    """
    return any(
        unicodedata.category(character) in {"Cc", "Cf", "Co", "Cn", "Cs"} for character in text
    )


def check_output(output: object, given_item_ids: Collection[str]) -> tuple[Rejection, ...]:
    """Every reason the output is not accepted. Empty means it is.

    ``output`` is the model's output, already parsed from JSON. ``given_item_ids`` are the
    identifiers of the items that were placed in the prompt, and of no others.
    """
    validator = contract_validator(load_schema(SCHEMA_NAME))
    broken = sorted(
        {
            ("/".join(str(part) for part in error.absolute_path), str(error.validator))
            for error in validator.iter_errors(output)
        }
    )
    if broken:
        # The later rules assume the shape the schema guarantees.
        return tuple(Rejection(SCHEMA, where, keyword) for where, keyword in broken)
    if not isinstance(output, dict):  # the schema has just established that it is
        return (Rejection(SCHEMA, "", "type"),)
    given = frozenset(given_item_ids)
    rejections: list[Rejection] = []
    for index, note in enumerate(output["notes"]):
        for position, cited in enumerate(note["cites"]):
            if cited not in given:
                rejections.append(Rejection(UNKNOWN_ITEM, f"notes/{index}/cites/{position}"))
        if has_control_characters(note["text"]):
            rejections.append(Rejection(CONTROL_CHARACTER, f"notes/{index}/text"))
        if resembles_a_link(note["text"]):
            rejections.append(Rejection(LINK, f"notes/{index}/text"))
    return tuple(rejections)
