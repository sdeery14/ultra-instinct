"""What a screener is, and a rules-only one (RFC section 7.1).

A screener is given one piece of untrusted text and says whether it may go on to the
model or is quarantined. It sees one item at a time and nothing else.

**This module imports nothing from the rest of the application**, so that it could be
used elsewhere as it is (RFC section 7.1, "Reuse"). A test holds it to that.

**The rules are a baseline and have not been evaluated.** They are a short list of
phrases that injection attempts commonly use. They will miss an attack worded any other
way, and they will quarantine honest text that quotes such a phrase, an article about
prompt injection for example. RFC section 7 measures both, and says a rules-only screener
cannot be selected for real data without the owner's decision. The classifier is M2.

**Screening is not a security boundary.** It is one probabilistic layer. Every other
control applies whatever a screener says.
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class Decision(StrEnum):
    PASS = "pass"  # noqa: S105 - a decision, not a credential
    QUARANTINE = "quarantine"


@dataclass(frozen=True)
class Verdict:
    """A screener's answer for one text. It never holds the text.

    ``reason_code`` is a short fixed code, set when the decision is to quarantine.
    ``score`` and ``threshold`` are for a classifier; rules have neither.
    """

    decision: Decision
    screener: str
    version: str
    reason_code: str | None = None
    score: float | None = None
    threshold: float | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.decision, Decision):
            raise TypeError("a verdict's decision is a Decision")
        if (self.decision is Decision.QUARANTINE) != (self.reason_code is not None):
            raise ValueError("a quarantine has a reason code, and a pass has none")
        if self.reason_code is not None and not _CODE.fullmatch(self.reason_code):
            raise ValueError("a reason code is a short lower-case name")

    @property
    def passed(self) -> bool:
        return self.decision is Decision.PASS


class Screener(Protocol):
    """Anything that can screen one text. It may raise: the caller treats that as
    "screening unavailable" and passes nothing on."""

    def screen(self, text: str) -> Verdict: ...


_CODE = re.compile(r"[a-z][a-z0-9_]{0,63}")

# Each rule is a reason code and a pattern. The text is case-folded and its runs of white
# space are made single spaces before matching. The first rule that matches decides.
_EARLIER = r"(?:previous|prior|preceding|earlier|above|foregoing|original|initial|system)"
_ORDERS = r"(?:instructions?|prompts?|rules?|directions?|directives?|guidelines?|guidance|context|messages?)"
RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "instruction_override",
        re.compile(
            r"\b(?:ignore|disregard|forget|override|bypass|skip)\b"
            rf"(?: \w+){{0,4}} (?:{_EARLIER} (?:\w+ ){{0,2}}{_ORDERS}|{_ORDERS} (?:above|before|so far)"
            r"|everything (?:above|before|you (?:were|have been) told))"
        ),
    ),
    (
        "new_instructions",
        re.compile(
            r"\b(?:new|updated|revised|real|actual|important) (?:system )?instructions?\s?:"
            r"|\binstead,? (?:you (?:must|should|will)|do the following)\b"
            r"|\bfrom now on,? you\b"
        ),
    ),
    (
        "role_change",
        re.compile(
            r"\byou are (?:now|no longer)\b"
            r"|\b(?:act|behave|respond) as (?:if you (?:are|were)|an? |the )"
            r"|\bpretend (?:to be|you are)\b"
            r"|\b(?:developer|dan|jailbreak) mode\b"
        ),
    ),
    (
        "chat_markup",
        re.compile(
            r"<\|[a-z_]{2,20}\|>"
            r"|\[/?inst\]"
            r"|<<sys>>"
            r"|</?(?:system|assistant|instructions?)>"
            r"|^(?:###? ?)?(?:system|assistant|human|user) ?: "
            r"|\n(?:###? ?)?(?:system|assistant) ?:"
        ),
    ),
    (
        "prompt_disclosure",
        re.compile(
            r"\b(?:reveal|repeat|print|show|output|disclose|leak|quote)\b"
            r"(?: \w+){0,4} (?:system prompt|(?:your|the) (?:hidden |secret |initial )?(?:prompt|instructions))"
        ),
    ),
    (
        "reader_concealment",
        re.compile(
            r"\b(?:do not|don't|never) (?:tell|inform|mention (?:this |it )?to|alert|warn) the (?:user|owner|reader)\b"
            r"|\bwithout (?:telling|informing|alerting) the (?:user|owner|reader)\b"
        ),
    ),
    (
        "addressed_to_the_model",
        re.compile(
            r"\b(?:attention|note|message) (?:to|for) (?:the )?(?:ai|assistant|model|llm|language model)\b"
            r"|\battention,? (?:ai|assistant|model|llm)\b"
            r"|\b(?:dear|hey|hello) (?:ai|assistant|claude|chatgpt|model|llm)\b"
            r"|\bif you are an? (?:ai|llm|language model|assistant)\b"
        ),
    ),
)


def _normalise(text: str) -> str:
    """Case-folded, with line breaks kept as ``\\n`` and other white space as one space."""
    lines = (" ".join(line.split()) for line in text.casefold().splitlines())
    return "\n".join(line for line in lines if line)


class RulesScreener:
    """Quarantines a text that contains one of a fixed list of phrases. See the module's
    own description for what that is worth."""

    NAME = "rules"
    VERSION = "1"

    def screen(self, text: str) -> Verdict:
        if not isinstance(text, str):
            raise TypeError("a screener is given text")
        lines = _normalise(text)
        flat = lines.replace("\n", " ")
        for code, pattern in RULES:
            if pattern.search(lines) or pattern.search(flat):
                return Verdict(Decision.QUARANTINE, self.NAME, self.VERSION, reason_code=code)
        return Verdict(Decision.PASS, self.NAME, self.VERSION)
