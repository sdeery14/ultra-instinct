"""The two rules on a composed briefing: citations and links (ADR-002, ADR-003).

Everything here is synthetic.
"""

import re
from pathlib import Path
from typing import Any

import pytest

from ultra_instinct.validation import briefing as rules

ROOT = Path(__file__).resolve().parents[2]
SHOWN = ["i1", "i2", "e1", "p1"]
COLLECTED = {"https://example.org/a", "http://example.net/b"}


# --- citations --------------------------------------------------------------------------------


@pytest.mark.parametrize("cites", [["i1"], ["i1", "e1", "p1"], ["p1", "i2"], []])
def test_a_note_may_cite_items_that_are_shown(cites: list[str]) -> None:
    assert rules.citation_problem(cites, SHOWN) is None


@pytest.mark.parametrize(
    "cites",
    [
        ["x9"],
        ["i1", "x9"],
        ["I1"],
        ["i1 "],
        [""],
        [7],
        [None],
        [["i1"]],
        [True],
    ],
    ids=[
        "unknown",
        "one unknown",
        "wrong case",
        "padded",
        "empty",
        "number",
        "null",
        "list",
        "bool",
    ],
)
def test_a_citation_of_anything_not_shown_is_refused(cites: list[Any]) -> None:
    assert rules.citation_problem(cites, SHOWN) == rules.NOT_SHOWN


def test_nothing_shown_means_nothing_can_be_cited() -> None:
    assert rules.citation_problem(["i1"], []) == rules.NOT_SHOWN
    assert rules.citation_problem([], []) is None


def test_an_identifier_two_shown_items_share_cannot_be_cited() -> None:
    shown = [*SHOWN, "i1"]  # a story and an event, say, both called i1
    assert rules.citation_problem(["i1"], shown) == rules.SHARED_IDENTIFIER
    assert rules.citation_problem(["i2", "i1"], shown) == rules.SHARED_IDENTIFIER
    # One that is not shared is still fine, and not being shown is reported first.
    assert rules.citation_problem(["i2"], shown) is None
    assert rules.citation_problem(["i1", "x9"], shown) == rules.NOT_SHOWN


def test_the_shown_identifiers_may_be_any_iterable_and_are_read_once() -> None:
    assert rules.citation_problem(["i1"], iter(SHOWN)) is None
    assert (
        rules.citation_problem(["i1"], (name for name in ["i1", "i1"])) == rules.SHARED_IDENTIFIER
    )


def test_every_code_has_fixed_words() -> None:
    assert set(rules.REASONS) == {rules.NOT_SHOWN, rules.SHARED_IDENTIFIER}
    assert all(words and "{" not in words for words in rules.REASONS.values())


# --- links ------------------------------------------------------------------------------------


def document(**changes: Any) -> dict[str, Any]:
    return {
        "sections": {
            "ai_briefing": {
                "stories": [
                    {
                        "item_id": "i1",
                        "summary": "Plain text that mentions https://not-a-link-field.test/ in passing.",
                        "evidence": [{"title": "A", "url": "https://example.org/a"}],
                    }
                ],
                "watchlist": [{"item_id": "w1", "headline": "H", "url": "http://example.net/b"}],
            }
        },
        **changes,
    }


def test_a_briefing_whose_every_link_was_collected_breaks_no_rule() -> None:
    assert rules.uncollected_links(document(), COLLECTED) == ()
    assert rules.uncollected_links({}, COLLECTED) == ()
    assert rules.uncollected_links({"sections": {}}, set()) == ()


def test_a_link_nothing_collected_is_found_and_located_but_not_repeated() -> None:
    forged = document()
    forged["sections"]["ai_briefing"]["watchlist"].append(
        {"item_id": "w2", "headline": "H", "url": "https://marker-forged.test/x"}
    )
    forged["sections"]["ai_briefing"]["stories"][0]["evidence"].append(
        {"title": "B", "url": "https://marker-forged.test/y"}
    )
    found = rules.uncollected_links(forged, COLLECTED)
    assert found == (
        "sections/ai_briefing/stories/0/evidence/1/url",
        "sections/ai_briefing/watchlist/1/url",
    )
    assert "marker-forged" not in repr(found)


@pytest.mark.parametrize(
    "address",
    [
        "https://example.org/a/",
        "https://example.org/a?x=1",
        "HTTPS://EXAMPLE.ORG/a",
        "https://example.org/A",
        " https://example.org/a",
        "javascript:alert(1)",
        "",
    ],
)
def test_only_the_exact_address_collected_is_accepted(address: str) -> None:
    forged = document()
    forged["sections"]["ai_briefing"]["watchlist"][0]["url"] = address
    assert rules.uncollected_links(forged, COLLECTED) == ("sections/ai_briefing/watchlist/0/url",)


def test_a_link_is_found_wherever_it_is(tmp_path: Path) -> None:
    deep = {"a": [{"b": ({"c": [{"url": "https://elsewhere.test/"}]},)}]}
    assert rules.uncollected_links(deep, COLLECTED) == ("a/0/b/0/c/0/url",)
    top = document(url="https://elsewhere.test/")
    assert rules.uncollected_links(top, COLLECTED) == ("url",)
    in_a_note = document(synthesis_notes=[{"note_id": "n1", "url": "https://elsewhere.test/"}])
    assert rules.uncollected_links(in_a_note, COLLECTED) == ("synthesis_notes/0/url",)


def test_nothing_collected_means_no_link_is_accepted() -> None:
    assert rules.uncollected_links(document(), set()) == (
        "sections/ai_briefing/stories/0/evidence/0/url",
        "sections/ai_briefing/watchlist/0/url",
    )


# --- where the rules live ---------------------------------------------------------------------


def test_the_rules_module_holds_rules_only() -> None:
    source = (ROOT / "src" / "ultra_instinct" / "validation" / "briefing.py").read_text(
        encoding="utf-8"
    )
    imports = re.findall(r"^\s*(?:from|import)\s+([\w.]+)", source, re.MULTILINE)
    assert set(imports) == {"collections", "collections.abc"}


def test_compose_calls_the_rules_and_keeps_none_of_its_own() -> None:
    source = (ROOT / "src" / "ultra_instinct" / "briefing" / "compose.py").read_text(
        encoding="utf-8"
    )
    assert "from ultra_instinct.validation import briefing as rules" in source
    assert source.count("rules.citation_problem(") == 1
    assert source.count("rules.uncollected_links(") == 1
    # Compose no longer looks for addresses, or counts citations, itself.
    code = source.split('"""', 2)[2]
    assert '"url"' not in code
    assert "not in collected" not in code
