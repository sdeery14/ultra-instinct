"""The contract schemas accept and reject their example documents as each manifest says.

Three contracts (ADR-003, ADR-004): ``calendar_snapshot.v1`` and ``integrated_briefing.v1``
are defined here; ``daily_briefing.v1`` is AI Briefing's, copied unchanged with its
published examples. The examples are for consumers to test against, so each is a plain
document and its label lives in the ``manifest.json`` beside it.
"""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from ultra_instinct.contracts import contract_validator, load_schema, schemas_directory

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = Path(__file__).parent
SETS = {
    "calendar_snapshot.v1": CONTRACTS / "calendar_snapshot_v1",
    "daily_briefing.v1": CONTRACTS / "daily_briefing_v1",
    "integrated_briefing.v1": CONTRACTS / "integrated_briefing_v1",
}
OURS = ["calendar_snapshot.v1", "integrated_briefing.v1"]
SYNTHETIC_HOSTS = {"example.org", "example.com", "example.net"}


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


SCHEMAS = {name: load_schema(name) for name in SETS}
VALIDATORS = {name: contract_validator(schema) for name, schema in SCHEMAS.items()}
MANIFESTS = {name: read_json(folder / "manifest.json") for name, folder in SETS.items()}


def failures(name: str, document: Any) -> set[tuple[str, str]]:
    """Every (location, keyword) the document breaks."""
    found: set[tuple[str, str]] = set()
    for error in VALIDATORS[name].iter_errors(document):
        where = "".join(f"/{part}" for part in error.absolute_path)
        found.add((where, str(error.validator)))
    return found


def cases(kind: str) -> list[Any]:
    return [
        pytest.param(name, entry, id=f"{name}:{entry['file']}")
        for name, manifest in MANIFESTS.items()
        for entry in manifest[kind]
    ]


def objects_in(node: Any) -> list[dict[str, Any]]:
    """Every subschema that describes an object with named properties."""
    found: list[dict[str, Any]] = []
    if isinstance(node, dict):
        if node.get("type") == "object":
            found.append(node)
        for value in node.values():
            found.extend(objects_in(value))
    elif isinstance(node, list):
        for value in node:
            found.extend(objects_in(value))
    return found


@pytest.mark.parametrize("name", list(SETS))
def test_the_schema_is_itself_valid_and_names_its_version(name: str) -> None:
    schema = SCHEMAS[name]
    Draft202012Validator.check_schema(schema)
    assert schema["title"] == name
    assert schema["properties"]["schema_version"] == {"const": name}
    assert schemas_directory() == REPO_ROOT / "schemas"


@pytest.mark.parametrize("name", list(SETS))
def test_the_schema_is_closed(name: str) -> None:
    objects = objects_in(SCHEMAS[name])
    assert objects
    assert all(o["additionalProperties"] is False for o in objects)


@pytest.mark.parametrize("name", list(SETS))
def test_every_string_and_list_has_a_maximum(name: str) -> None:
    unbounded: list[str] = []

    def walk(node: Any, where: str) -> None:
        if isinstance(node, dict):
            if node.get("type") == "string" and "maxLength" not in node:
                unbounded.append(where)
            if node.get("type") == "array" and "maxItems" not in node:
                unbounded.append(where)
            for key, value in node.items():
                walk(value, f"{where}/{key}")
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, f"{where}/{index}")

    walk(SCHEMAS[name], "")
    assert unbounded == []


@pytest.mark.parametrize("name", list(SETS))
def test_the_manifest_lists_exactly_the_example_files(name: str) -> None:
    manifest, folder = MANIFESTS[name], SETS[name]
    entries = manifest["valid"] + manifest["invalid"]
    listed = [entry["file"] for entry in entries]
    assert len(listed) == len(set(listed))
    on_disk = {p.relative_to(folder).as_posix() for p in folder.rglob("*.json")}
    assert set(listed) | {"manifest.json"} == on_disk
    assert all(entry["file"].startswith("valid/") for entry in manifest["valid"])
    assert all(entry["file"].startswith("invalid/") for entry in manifest["invalid"])
    assert all(entry["shows"].strip() for entry in entries)
    assert manifest["schema"] == f"schemas/{name}.schema.json"


@pytest.mark.parametrize(("name", "entry"), cases("valid"))
def test_a_valid_example_validates(name: str, entry: dict[str, str]) -> None:
    assert failures(name, read_json(SETS[name] / entry["file"])) == set()


@pytest.mark.parametrize(("name", "entry"), cases("invalid"))
def test_an_invalid_example_fails_for_its_stated_reason(name: str, entry: dict[str, str]) -> None:
    found = failures(name, read_json(SETS[name] / entry["file"]))
    assert (entry["at"], entry["keyword"]) in found, f"{entry['shows']} Got: {sorted(found)}"


@pytest.mark.parametrize(("name", "entry"), cases("invalid"))
def test_an_invalid_example_breaks_one_rule_only(name: str, entry: dict[str, str]) -> None:
    # Each example isolates one rule, so a consumer can tell which rule it is testing.
    found = failures(name, read_json(SETS[name] / entry["file"]))
    if entry["keyword"] == "pattern":
        # Text that is not shaped like a date also fails the date format, and may be
        # longer than a date, at the same place.
        found.discard((entry["at"], "format"))
        found.discard((entry["at"], "maxLength"))
    assert found == {(entry["at"], entry["keyword"])}


@pytest.mark.parametrize("name", list(SETS))
def test_the_examples_cover_the_statuses_and_stay_synthetic(name: str) -> None:
    for path in SETS[name].rglob("*.json"):
        text = path.read_text(encoding="utf-8")
        hosts = {part.split("/")[2] for part in text.split('"') if part.startswith("http")}
        assert hosts <= SYNTHETIC_HOSTS, path.name
    if "status" in SCHEMAS[name]["properties"]:
        statuses = {read_json(SETS[name] / e["file"])["status"] for e in MANIFESTS[name]["valid"]}
        assert statuses == set(SCHEMAS[name]["properties"]["status"]["enum"])


# --- Unknown fields --------------------------------------------------------------------------


@pytest.mark.parametrize("name", OURS)
def test_an_unknown_field_is_rejected_in_every_object(name: str) -> None:
    """Add a field nobody defined to each object of a valid document, one at a time."""
    document = read_json(SETS[name] / MANIFESTS[name]["valid"][0]["file"])
    places: list[list[str | int]] = []

    def walk(node: Any, path: list[str | int]) -> None:
        if isinstance(node, dict):
            places.append(path)
            for key, value in node.items():
                walk(value, [*path, key])
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, [*path, index])

    walk(document, [])
    assert len(places) >= 3
    for path in places:
        changed = json.loads(json.dumps(document))
        target = changed
        for part in path:
            target = target[part]
        target["field_nobody_defined"] = "x"
        where = "".join(f"/{part}" for part in path)
        assert (where, "additionalProperties") in failures(name, changed), where


@pytest.mark.parametrize("field", ["description", "attendees", "location", "organizer", "url"])
def test_a_calendar_event_carries_nothing_beyond_the_minimum(field: str) -> None:
    # ADR-004 decision 3: descriptions, attendees and locations are not written.
    for name, events in (
        ("calendar_snapshot.v1", ["events"]),
        ("integrated_briefing.v1", ["sections", "calendar", "events"]),
    ):
        document = read_json(SETS[name] / MANIFESTS[name]["valid"][0]["file"])
        target = document
        for part in events:
            target = target[part]
        target[0][field] = "x"
        where = "".join(f"/{part}" for part in events) + "/0"
        assert failures(name, document) == {(where, "additionalProperties")}


# --- Links -----------------------------------------------------------------------------------

LINKS = [
    ["sections", "ai_briefing", "stories", 0, "evidence", 0, "url"],
    ["sections", "ai_briefing", "watchlist", 0, "url"],
]


def with_link(path: list[str | int], value: str) -> Any:
    document = read_json(SETS["integrated_briefing.v1"] / "valid" / "ready_typical.json")
    target = document
    for part in path[:-1]:
        target = target[part]
    target[path[-1]] = value
    return document


@pytest.mark.parametrize("path", LINKS)
@pytest.mark.parametrize(
    "address",
    [
        "javascript:alert(1)",
        "data:text/html,x",
        "file:///etc/hosts",
        "ftp://example.org/x",
        "mailto:someone@example.org",
        "//example.org/x",
        "example.org/x",
        "HTTPS://example.org/x",
        " https://example.org/x",
        "https://example.org/a b",
        'https://example.org/"x',
        "https://example.org/<x>",
    ],
)
def test_a_link_that_is_not_plain_http_or_https_is_rejected(
    path: list[str | int], address: str
) -> None:
    where = "".join(f"/{part}" for part in path)
    assert (where, "pattern") in failures("integrated_briefing.v1", with_link(path, address))


@pytest.mark.parametrize("path", LINKS)
@pytest.mark.parametrize("address", ["https://example.org/x", "http://example.org/x?a=1#b"])
def test_an_http_or_https_link_is_accepted(path: list[str | int], address: str) -> None:
    assert failures("integrated_briefing.v1", with_link(path, address)) == set()


def test_links_exist_only_where_ai_briefing_exports_them() -> None:
    """No calendar event, purchase, note or notice has a link field (ADR-003 decision 3)."""
    for name in OURS:
        defs = SCHEMAS[name]["$defs"]
        with_links = {
            key
            for key, schema in defs.items()
            if any(
                prop.get("$ref") == "#/$defs/web_url"
                for prop in schema.get("properties", {}).values()
            )
        }
        expected = {"evidence", "watch_item"} if name == "integrated_briefing.v1" else set()
        assert with_links == expected


# --- Dates -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "field", "value"),
    [
        ("integrated_briefing.v1", "local_date", "2026-02-31"),
        ("integrated_briefing.v1", "local_date", "2026-02-29"),  # 2026 is not a leap year
        ("integrated_briefing.v1", "generated_at", "2026-02-30T10:00:00Z"),
        ("calendar_snapshot.v1", "window_end", "2026-04-31"),
        ("calendar_snapshot.v1", "generated_at", "2026-11-31T10:00:00Z"),
    ],
)
def test_an_impossible_date_is_rejected_although_it_matches_the_pattern(
    name: str, field: str, value: str
) -> None:
    document = read_json(SETS[name] / MANIFESTS[name]["valid"][0]["file"])
    document[field] = value
    assert failures(name, document) == {(f"/{field}", "format")}
    # The schema alone, without the format checks, would let it through. That is why a
    # contract is its schema together with contract_validator.
    assert Draft202012Validator(SCHEMAS[name]).is_valid(document)


def test_a_real_leap_day_is_accepted() -> None:
    document = read_json(SETS["integrated_briefing.v1"] / "valid" / "ready_typical.json")
    document["local_date"] = "2028-02-29"
    assert failures("integrated_briefing.v1", document) == set()


@pytest.mark.parametrize("name", list(SETS))
def test_the_schema_says_that_the_date_formats_are_asserted(name: str) -> None:
    assert "must assert the date and date-time formats" in SCHEMAS[name]["description"]


# --- AI Briefing's section is carried through unchanged (ADR-003 decision 5) --------------------


@pytest.mark.parametrize(
    "definition", ["story", "evidence", "watch_item", "concept_note", "web_url"]
)
def test_the_integrated_briefing_uses_ai_briefings_own_definitions(definition: str) -> None:
    ours = SCHEMAS["integrated_briefing.v1"]["$defs"][definition]
    theirs = SCHEMAS["daily_briefing.v1"]["$defs"][definition]
    assert ours == theirs


def test_the_integrated_briefing_keeps_ai_briefings_limits() -> None:
    section = SCHEMAS["integrated_briefing.v1"]["$defs"]["ai_briefing_section"]["properties"]
    theirs = SCHEMAS["daily_briefing.v1"]["properties"]
    assert section["stories"]["maxItems"] == theirs["stories"]["maxItems"]
    assert section["watchlist"]["maxItems"] == theirs["watchlist"]["maxItems"]


def test_the_integrated_briefing_keeps_ai_briefings_concept_note_rule() -> None:
    # In AI Briefing's contract a concept note requires at least one story. The section
    # carries the same rule, so a note cannot outlive the stories it is tied to.
    rule = {
        "if": {"required": ["concept_note"]},
        "then": {"properties": {"stories": {"minItems": 1}}},
    }
    assert rule in SCHEMAS["daily_briefing.v1"]["allOf"]
    assert rule in SCHEMAS["integrated_briefing.v1"]["$defs"]["ai_briefing_section"]["allOf"]


@pytest.mark.parametrize("stories_kept", [0, 1])
def test_a_concept_note_survives_only_with_a_story(stories_kept: int) -> None:
    document = read_json(SETS["integrated_briefing.v1"] / "valid" / "ready_typical.json")
    section = document["sections"]["ai_briefing"]
    assert "concept_note" in section
    section["stories"] = section["stories"][:stories_kept]
    expected = set() if stories_kept else {("/sections/ai_briefing/stories", "minItems")}
    assert failures("integrated_briefing.v1", document) == expected


@pytest.mark.parametrize("example", [e["file"] for e in MANIFESTS["daily_briefing.v1"]["valid"]])
def test_every_valid_ai_briefing_example_fits_in_the_integrated_briefing(example: str) -> None:
    theirs = read_json(SETS["daily_briefing.v1"] / example)
    document = read_json(SETS["integrated_briefing.v1"] / "valid" / "ready_no_synthesis.json")
    section = document["sections"]["ai_briefing"]
    section["stories"] = theirs["stories"]
    section["watchlist"] = theirs["watchlist"]
    section.pop("concept_note", None)
    if "concept_note" in theirs:
        section["concept_note"] = theirs["concept_note"]
    assert failures("integrated_briefing.v1", document) == set()


# --- The copy of AI Briefing's contract -----------------------------------------------------


def test_the_copied_schema_is_byte_identical_to_its_recorded_source() -> None:
    record = read_json(REPO_ROOT / "schemas" / "provenance.json")
    (copy,) = record["copies"]
    data = (REPO_ROOT / copy["file"]).read_bytes()
    assert b"\r" not in data
    assert hashlib.sha256(data).hexdigest() == copy["sha256"]
    # The identifier Git gives the file's content: anyone can compare it with the blob at
    # the recorded commit in the source repository.
    blob = hashlib.sha1(b"blob %d\x00" % len(data) + data, usedforsecurity=False).hexdigest()
    assert blob == copy["git_blob"]
    assert len(copy["source_commit"]) == 40
    assert copy["source_path"] == "schemas/daily_briefing.v1.schema.json"


def test_ai_briefings_published_examples_are_all_present() -> None:
    manifest = MANIFESTS["daily_briefing.v1"]
    assert len(manifest["valid"]) == 7
    assert len(manifest["invalid"]) == 30
    consumer = CONTRACTS / "daily_briefing_v1_consumer"
    assert (consumer / "cases.json").is_file()
    assert (consumer / "truncated.json").is_file()
