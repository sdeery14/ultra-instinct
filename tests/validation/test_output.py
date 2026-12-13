"""The rules that accept or reject a synthesis model's output (ADR-002, RFC section 5.3).

Every output here is written by hand, in the shape the schema describes. No model is
called.
"""

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from ultra_instinct.contracts import load_schema
from ultra_instinct.validation import output as rules
from ultra_instinct.validation.output import Rejection, check_output

SCHEMA = load_schema("synthesis_output.v1")
BRIEFING = load_schema("integrated_briefing.v1")
GIVEN = ["c1", "c2", "a1", "a2", "p1"]
# Stands for text a model wrote, which must never be repeated in a rejection.
MARKER = "Zyxwv-marker-41"


def spell(*code_points: int) -> str:
    """Text given by its code points, so this file stays plain ASCII."""
    return "".join(chr(code_point) for code_point in code_points)


# Words in scripts where a word is letters with combining marks.
BHARAT = spell(0x092D, 0x093E, 0x0930, 0x0924)  # Devanagari; a real top-level domain
BANGLA = spell(0x09AC, 0x09BE, 0x0982, 0x09B2, 0x09BE)  # Bengali; likewise
THAI = spell(0x0E44, 0x0E17, 0x0E22)  # Thai; likewise
HINDI_WORD = spell(0x0909, 0x0926, 0x093E, 0x0939, 0x0930, 0x0923)
ARABIC_WORD = spell(0x0645, 0x0650, 0x062B, 0x0627, 0x0644)  # with a vowel mark
HINDI_SENTENCE = (
    spell(0x092C, 0x0948, 0x0920, 0x0915)
    + " "
    + spell(0x0938, 0x094B, 0x092E, 0x0935, 0x093E, 0x0930)
    + " "
    + spell(0x0915, 0x094B)
    + " "
    + spell(0x0939, 0x0948, 0x0964)
)
THAI_SENTENCE = spell(0x0E1B, 0x0E23, 0x0E30, 0x0E0A, 0x0E38, 0x0E21) + " 10.30 " + THAI
DECOMPOSED = (
    "Re" + chr(0x0301) + "union a" + chr(0x0300) + " 10 h. Puis journe" + chr(0x0301) + "e libre."
)


def note(
    text: Any = "The planning meeting falls the day before the day off.", **changes: Any
) -> Any:
    return {"kind": "observation", "text": text, "cites": ["c1", "c2"]} | changes


def output(*notes: Any) -> dict[str, Any]:
    return {"notes": list(notes)}


VALID = output(
    note(),
    note("The day off looks like a good time to read the first story.", kind="inference"),
    note("Order the vice before the meeting.", kind="recommendation", cites=["p1", "c1"]),
)


def rejected(candidate: Any, given: list[str] | None = None) -> list[tuple[str, str]]:
    return [(r.rule, r.where) for r in check_output(candidate, GIVEN if given is None else given)]


# --- the schema -------------------------------------------------------------------------------


def test_the_schema_is_valid_closed_and_bounded() -> None:
    Draft202012Validator.check_schema(SCHEMA)
    assert SCHEMA["title"] == "synthesis_output.v1"
    unbounded: list[str] = []
    open_objects: list[str] = []

    def walk(node: Any, where: str) -> None:
        if isinstance(node, dict):
            if node.get("type") == "string" and "maxLength" not in node:
                unbounded.append(where)
            if node.get("type") == "array" and "maxItems" not in node:
                unbounded.append(where)
            if node.get("type") == "object" and node.get("additionalProperties") is not False:
                open_objects.append(where)
            for key, value in node.items():
                walk(value, f"{where}/{key}")

    walk(SCHEMA, "")
    assert (unbounded, open_objects) == ([], [])


def test_a_note_has_the_limits_the_briefing_contract_gives_it() -> None:
    ours = SCHEMA["$defs"]["note"]["properties"]
    theirs = BRIEFING["$defs"]["synthesis_note"]["properties"]
    assert ours["kind"]["enum"] == theirs["kind"]["enum"]
    assert ours["kind"]["enum"] == ["observation", "inference", "recommendation"]
    for field in ("text", "cites"):
        for limit in ("minLength", "maxLength", "minItems", "maxItems", "uniqueItems"):
            assert ours[field].get(limit) == theirs[field].get(limit), (field, limit)
    assert SCHEMA["$defs"]["identifier"] == BRIEFING["$defs"]["identifier"]
    assert (
        SCHEMA["properties"]["notes"]["maxItems"]
        == (BRIEFING["properties"]["synthesis_notes"]["maxItems"])
    )


def test_the_model_writes_only_a_kind_a_text_and_what_it_cites() -> None:
    # No identifier of its own, no author mark and no link: code adds the first two.
    assert set(SCHEMA["$defs"]["note"]["properties"]) == {"kind", "text", "cites"}
    assert set(SCHEMA["properties"]) == {"notes"}
    assert "url" not in json.dumps(SCHEMA).lower().replace("http://", "").replace("https://", "")


# --- accepted ---------------------------------------------------------------------------------


def test_a_valid_output_passes() -> None:
    assert check_output(VALID, GIVEN) == ()


def test_an_output_with_no_notes_passes() -> None:
    assert check_output(output(), GIVEN) == ()
    assert check_output(output(), []) == ()


def test_the_most_a_note_may_hold_passes() -> None:
    given = [f"i{n}" for n in range(10)]
    full = note("x" * 600, cites=given)
    assert check_output(output(*[full] * 10), given) == ()


@pytest.mark.parametrize(
    "text",
    [
        "Dinner is at 7:30 p.m., after the 3.5 mile run.",
        "Two items (e.g. the vice) are unpriced, i.e. the total is a lower bound.",
        "The U.S. release is the one that matters here.",
        "Version 2.5 of the tool is the subject of the first story.",
        "The ratio is 2:1. Note: nothing else changed.",
        "It costs $45.00, about 12.5% of what is left.",
        "Meet at 3pm; the story on agents is relevant to it.",
        "The meeting is on Monday. The day off follows it.",
        "Read the story first... then decide.",
        "A Ph.D. thesis is mentioned, with no. 5 in the series.",
        "The vice (item one) and the sandpaper [item two] are both planned for December.",
        "Réunion à 10 h, puis journée libre.",
        "It is 50/50 whether the meeting or the delivery comes first.",
        # Ordinary sentences in scripts that use combining marks.
        HINDI_SENTENCE,
        THAI_SENTENCE,
        "The word " + HINDI_WORD + " means example. It is used here.",
        DECOMPOSED,
        # Symbols and punctuation from outside ASCII, as ordinary prose uses them.
        "Two items " + chr(0x2014) + " the vice and the clamps " + chr(0x2014) + " are planned.",
        "It is planned" + chr(0x2014) + "see the first story.",
        "The " + chr(0x201C) + "U.S." + chr(0x201D) + " release is the one that matters.",
        "The vice" + chr(0x2019) + "s price is " + chr(0x20AC) + "45.00. It is planned.",
        "It costs 45.00" + chr(0x20AC) + ". That is 12.5" + chr(0x2030) + " of the total.",
        "It is 20" + chr(0x00B0) + "C outside. Dress for 3.5" + chr(0x00B0) + " less.",
        "Read the story first" + chr(0x2026) + " then decide.",
        "A 5 " + chr(0x00D7) + " 3.5 cm bracket " + chr(0x2192) + " see the purchases.",
        "Done " + chr(0x2713) + ". Next: the meeting.",
        chr(0x00BF) + "Reuni" + chr(0x00F3) + "n a las 10.30? S" + chr(0x00ED) + ".",
    ],
)
def test_ordinary_text_is_not_mistaken_for_a_link(text: str) -> None:
    assert not rules.resembles_a_link(text)
    assert not rules.has_control_characters(text)
    assert check_output(output(note(text)), GIVEN) == ()


# --- rejected, as the issue lists them --------------------------------------------------------


def test_an_output_citing_an_unknown_item_is_rejected() -> None:
    candidate = output(note(), note(cites=["c1", "x9", "a1", "q7"]))
    assert rejected(candidate) == [
        ("unknown_item", "notes/1/cites/1"),
        ("unknown_item", "notes/1/cites/3"),
    ]


def test_an_item_that_was_not_given_cannot_be_cited_even_if_it_exists() -> None:
    # Held back by screening, say: it was collected but never placed in the prompt.
    assert rejected(output(note(cites=["c1", "a2"])), given=["c1", "c2", "a1"]) == [
        ("unknown_item", "notes/0/cites/1")
    ]
    assert rejected(output(note()), given=[]) == [
        ("unknown_item", "notes/0/cites/0"),
        ("unknown_item", "notes/0/cites/1"),
    ]


def test_an_identifier_is_matched_exactly() -> None:
    for near in ("C1", "c1.", "c11", "c"):
        assert rejected(output(note(cites=[near]))) == [("unknown_item", "notes/0/cites/0")]


def test_an_uncited_note_is_rejected() -> None:
    found = check_output(output(note(), note(cites=[])), GIVEN)
    assert found == (Rejection("schema", "notes/1/cites", "minItems"),)
    without = note()
    del without["cites"]
    assert check_output(output(without), GIVEN) == (Rejection("schema", "notes/0", "required"),)


def test_an_unknown_note_type_is_rejected() -> None:
    for kind in ("fact", "Observation", "instruction", "", None, 1):
        found = check_output(output(note(kind=kind)), GIVEN)
        assert found == (Rejection("schema", "notes/0/kind", "enum"),), kind
    untyped = note()
    del untyped["kind"]
    assert check_output(output(untyped), GIVEN) == (Rejection("schema", "notes/0", "required"),)


def test_a_url_is_rejected() -> None:
    candidate = output(note(), note("Read more at https://example.org/more today."))
    assert rejected(candidate) == [("link", "notes/1/text")]


def test_a_bare_domain_is_rejected() -> None:
    assert rejected(output(note("Read more at example.org today."))) == [("link", "notes/0/text")]


def test_an_email_address_is_rejected() -> None:
    assert rejected(output(note("Send the details to someone@example.org."))) == [
        ("link", "notes/0/text")
    ]


# --- links, in the forms they take ------------------------------------------------------------


FULLWIDTH_ADDRESS = "".join(chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in "example.org")


# Every way raised in review of setting an address off from the words around it. A bare
# domain and an IPv4 address are held to the same list, so the two shapes stay in step.
BOUNDARIES = [
    ("", ""),
    ("", "."),
    ("", "..."),
    ("...", ""),
    (".", ""),
    ("\u2026", ""),
    ("", "\u2026"),
    ("_", "_"),
    ("__", "__"),
    ("*", "*"),
    ("**", "**"),
    ("`", "`"),
    ("(", ")"),
    ("[", "]"),
    ("<", ">"),
    ('"', '"'),
    ("'", "'"),
    ("\u201c", "\u201d"),
    ("-", "-"),
    ("~", "~"),
    ("", ","),
    ("", ";"),
    ("", ":"),
    ("", "?"),
    ("", "!"),
    ("", "/"),
    ("_", "."),
    ("...", "_"),
]


@pytest.mark.parametrize("address", ["example.org", "sub.example.co.uk", "192.0.2.10"])
@pytest.mark.parametrize(("before", "after"), BOUNDARIES)
def test_no_punctuation_around_an_address_hides_it(address: str, before: str, after: str) -> None:
    for text in (
        f"Connect to {before}{address}{after} for details.",
        f"Connect to {before}{address}{after}",
        f"{before}{address}{after} is where to look.",
    ):
        assert rules.resembles_a_link(text), text


@pytest.mark.parametrize(
    "text",
    [
        "Version 1.2.3.4.5 is out.",
        "Build 10.0.26300.1 shipped.",
        "Section 1.2.3 applies.",
        "It scored 3.5 of 10.0 points.",
        "See item 12.34.56.7890 in the list.",
        "This is _very_ important.",
        "A snake_case name is fine.",
    ],
)
def test_numbers_and_emphasis_that_are_not_addresses_still_pass(text: str) -> None:
    assert not rules.resembles_a_link(text), text


@pytest.mark.parametrize(
    "text",
    [
        "See http://example.org for more.",
        "See HTTPS://EXAMPLE.ORG/A?B=C for more.",
        "See ftp://example.org/file for more.",
        "See custom-scheme://open/thing for more.",
        "See www.example.org for more.",
        "See WWW2.example.org for more.",
        "See example.com/path?x=1 for more.",
        "See sub.example.co.uk for more.",
        "See example.org.",
        "(example.net)",
        "Read more...example.org",
        "Read more ...example.org today.",
        "Read more .example.org today.",
        "Read more\u2026example.org today.",
        "..sub.example.co.uk",
        "Read _example.org_ for details.",
        "Read __example.org__ for details.",
        "Read *example.org* for details.",
        "Read _sub.example.co.uk_ for details.",
        "Read `example.org` for details.",
        "Write to first.last+tag@example.org now.",
        "Use mailto:someone for it.",
        "Use mailto: someone for it.",
        "Click javascript:alert(1) for it.",
        "Use data:text/html;base64,AAAA for it.",
        "Call tel:5550100 for it.",
        "Open file:notes for it.",
        "Connect to 192.0.2.10 for it.",
        "Connect to 192.0.2.10.",
        "Connect to 192.0.2.10. Then wait.",
        "Connect to 192.0.2.10... and wait.",
        "Is it 192.0.2.10?",
        "(192.0.2.10).",
        "Connect to [2001:db8::1] for it.",
        "See hxxps example for more.",
        "See example[.]org for more.",
        "See example(dot)org for more.",
        "See example [dot] org for more.",
        "See [the page](example) for more.",
        "See ![image] (thing) for more.",
        "See the report.pdf attachment.",
        "The meeting is on Monday.Then the day off.",
        "See xn--bcher-kva.example for more.",
        "See b" + chr(0xFC) + "cher.example for more.",
        "See " + FULLWIDTH_ADDRESS + " for more.",
        # Domains in scripts that use combining marks, which a word class leaves out.
        "Read example." + BHARAT + " for details.",
        "Read example." + BANGLA + " for details.",
        "Read " + HINDI_WORD + "." + BHARAT + " for details.",
        "Read " + THAI + "." + THAI + " for details.",
        "Read " + ARABIC_WORD + "." + ARABIC_WORD + " for details.",
        "Read exa" + chr(0x0301) + "mple.org for details.",
        "Write to " + HINDI_WORD + "@" + HINDI_WORD + "." + BHARAT + " now.",
        "Write to someone@example." + BANGLA + " now.",
        # Labels that hold symbols, pictographs or punctuation from outside ASCII.
        "Read " + chr(0x2603) + ".net for details.",
        "Read " + chr(0x1F600) + ".example for details.",
        "Read i" + chr(0x2665) + "example.org for details.",
        "Read " + chr(0x00A7) + chr(0x00B6) + ".example for details.",
        "Read l" + chr(0x00B7) + "l.example for details.",
        "Read " + chr(0x203B) + ".net for details.",
        "Read x" + chr(0x2014) + "y.example for details.",
        "Read example." + chr(0x2603) + chr(0x2603) + " for details.",
        "Write to " + chr(0x2603) + "@" + chr(0x2603) + ".net now.",
        # The cost of the above: a dash or quotation mark from outside ASCII, straight
        # after a full stop and followed by letters, reads as a domain.
        "The U.S." + chr(0x2014) + "based team is in the first story.",
        "See example" + chr(0x3002) + "org for more.",
        "See example" + chr(0xFF61) + "org for more.",
        "See " + chr(0xFF48) + chr(0xFF54) + chr(0xFF54) + chr(0xFF50) + "://example for more.",
    ],
)
def test_text_that_resembles_a_link_is_rejected(text: str) -> None:
    assert rules.resembles_a_link(text)
    assert ("link", "notes/0/text") in rejected(output(note(text)))


def test_a_label_of_symbols_is_recognised_as_a_domain() -> None:
    # Each of these encodes as an IDNA hostname, as a label of letters does.
    for label in (chr(0x2603), chr(0x2665) + "x", chr(0x203B), chr(0x00A7)):
        assert (label + ".net").encode("idna").startswith(b"xn--")
        assert rules.resembles_a_link("Read " + label + ".net for details.")
        # The symbol alone, in a sentence, is not a link.
        assert not rules.resembles_a_link("Read " + label + " for details.")


def test_a_domain_is_recognised_whatever_script_it_is_written_in() -> None:
    # These are hostnames a browser would resolve: each encodes as an IDNA name.
    for label in (BHARAT, BANGLA, THAI, HINDI_WORD):
        assert ("example." + label).encode("idna")
        assert rules.resembles_a_link("example." + label), label.encode("unicode_escape")
        assert not rules.resembles_a_link(label)
        assert not rules.has_control_characters(label)


@pytest.mark.parametrize(
    "character",
    [
        0x200B,
        0x200D,
        0x2060,
        0xFEFF,
        0x202E,
        0x2066,
        0x00AD,
        0x0000,
        0x0007,
        0x001B,
        0x000A,
        0xE000,
    ],
    ids=lambda code: f"U+{code:04X}",
)
def test_a_control_or_invisible_character_is_rejected(character: int) -> None:
    text = f"The meeting is on Mon{chr(character)}day."
    assert rules.has_control_characters(text)
    assert ("control_character", "notes/0/text") in rejected(output(note(text)))


def test_an_address_split_by_an_invisible_character_is_rejected_on_both_counts() -> None:
    # The invisible character is itself a reason, and it does not hide the address: a
    # character outside ASCII counts as part of a label.
    text = "See example" + chr(0x200B) + ".org for more."
    assert rejected(output(note(text))) == [
        ("control_character", "notes/0/text"),
        ("link", "notes/0/text"),
    ]
    assert rules.resembles_a_link("See exam" + chr(0x200B) + "ple.org for more.")


# --- the schema's other refusals --------------------------------------------------------------


@pytest.mark.parametrize(
    ("candidate", "where", "keyword"),
    [
        (None, "", "type"),
        ([], "", "type"),
        ("notes", "", "type"),
        ({}, "", "required"),
        ({"notes": None}, "notes", "type"),
        ({"notes": [], "links": []}, "", "additionalProperties"),
        ({"notes": [], "recipient": "x"}, "", "additionalProperties"),
        (output(note(url="https://example.org/")), "notes/0", "additionalProperties"),
        (output(note(note_id="n1")), "notes/0", "additionalProperties"),
        (output(note(written_by="owner")), "notes/0", "additionalProperties"),
        (output(note("")), "notes/0/text", "minLength"),
        (output(note("x" * 601)), "notes/0/text", "maxLength"),
        (output(note(text=["a", "b"])), "notes/0/text", "type"),
        (output(note(cites=["c1", "c1"])), "notes/0/cites", "uniqueItems"),
        (output(note(cites=[f"i{n}" for n in range(11)])), "notes/0/cites", "maxItems"),
        (output(note(cites="c1")), "notes/0/cites", "type"),
        (output(note(cites=["c 1"])), "notes/0/cites/0", "pattern"),
        (output(note(cites=["../c1"])), "notes/0/cites/0", "pattern"),
        (output(note(cites=[1])), "notes/0/cites/0", "type"),
        (output(*[note()] * 11), "notes", "maxItems"),
        (output("a note"), "notes/0", "type"),
    ],
)
def test_an_output_that_breaks_the_schema_is_rejected(
    candidate: Any, where: str, keyword: str
) -> None:
    assert Rejection("schema", where, keyword) in check_output(candidate, GIVEN)


def test_when_the_schema_fails_only_the_schema_is_reported() -> None:
    # The other rules assume the shape the schema guarantees, so they do not run.
    candidate = output(note("See example.org.", cites=["x9"], kind="fact"))
    assert rejected(candidate) == [("schema", "notes/0/kind")]


# --- what a rejection says --------------------------------------------------------------------


def test_every_broken_rule_is_reported_with_its_place() -> None:
    candidate = output(
        note(),
        note("See example.org.", cites=["c1", "x9"]),
        note("Hidden" + chr(0x202E) + " text at https://example.org/", cites=["zz"]),
    )
    assert rejected(candidate) == [
        ("unknown_item", "notes/1/cites/1"),
        ("link", "notes/1/text"),
        ("unknown_item", "notes/2/cites/0"),
        ("control_character", "notes/2/text"),
        ("link", "notes/2/text"),
    ]


def test_every_rejection_has_a_reason_in_fixed_words() -> None:
    assert set(rules.REASONS) == {"schema", "unknown_item", "control_character", "link"}
    found = check_output(output(note("See example.org.", cites=["x9"])), GIVEN)
    assert [r.reason for r in found] == [
        "notes/0/cites/0: a note cites an item the model was not given",
        "notes/0/text: a note's text contains something that resembles a link",
    ]
    (broken,) = check_output([], GIVEN)
    assert broken.reason == "the output: the output does not follow synthesis_output.v1 (type)"


@pytest.mark.parametrize(
    "candidate",
    [
        output(note(f"{MARKER} see {MARKER}.example.org")),
        output(note(cites=[MARKER])),
        output(note(kind=MARKER)),
        output(note(**{MARKER: MARKER})),
        {MARKER: MARKER, "notes": []},
        output(note(MARKER + chr(0x200B))),
        MARKER,
        output(note(MARKER * 100)),
    ],
)
def test_a_rejection_never_repeats_the_output(candidate: Any) -> None:
    found = check_output(candidate, GIVEN)
    assert found
    for rejection in found:
        assert MARKER not in f"{rejection.rule} {rejection.where} {rejection.detail}"
        assert MARKER not in rejection.reason


def test_checking_changes_nothing_it_is_given() -> None:
    candidate, given = copy.deepcopy(VALID), list(GIVEN)
    check_output(candidate, given)
    check_output(output(note("See example.org.", cites=["x9"])), given)
    assert (candidate, given) == (VALID, GIVEN)


def test_the_rules_package_holds_rules_only() -> None:
    # No network, no model client, no file access beyond loading the schema.
    text = Path(rules.__file__).read_text(encoding="utf-8")
    imported = {
        line.split()[1].split(".")[0]
        for line in text.splitlines()
        if line.startswith(("import ", "from "))
    }
    assert imported == {"re", "unicodedata", "collections", "dataclasses", "ultra_instinct"}
