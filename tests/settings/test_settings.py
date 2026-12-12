"""``config/settings.yaml`` and its loader (M1 issue 1.4; ADR-002, ADR-005)."""

import copy
import re
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml

from ultra_instinct import settings as settings_module
from ultra_instinct.settings import (
    Effort,
    Settings,
    SettingsError,
    config_directory,
    load_settings,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG = REPO_ROOT / "config"
SHIPPED: dict[str, Any] = yaml.safe_load((CONFIG / "settings.yaml").read_text(encoding="utf-8"))

Change = Callable[[dict[str, Any]], None]

# Shaped like a pasted key, and assembled here so that no key-shaped literal is in the
# repository for a secret scanner to find. It is not a credential.
PASTED_KEY = "sk-" + "-".join(["example"] * 5)


def load_changed(tmp_path: Path, change: Change) -> Settings:
    data = copy.deepcopy(SHIPPED)
    change(data)
    target = tmp_path / "settings.yaml"
    target.write_text(yaml.safe_dump(data), encoding="utf-8")
    return load_settings(target)


def refused(tmp_path: Path, change: Change) -> str:
    with pytest.raises(SettingsError) as caught:
        load_changed(tmp_path, change)
    return str(caught.value)


def put(*path: str, value: Any) -> Change:
    def change(data: dict[str, Any]) -> None:
        target = data
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value

    return change


def drop(*path: str) -> Change:
    def change(data: dict[str, Any]) -> None:
        target = data
        for key in path[:-1]:
            target = target[key]
        del target[path[-1]]

    return change


# --- The shipped configuration ---------------------------------------------------------------


def test_the_shipped_configuration_loads_into_typed_settings() -> None:
    loaded = load_settings()
    assert config_directory() == CONFIG
    assert loaded.timezone == "America/New_York"
    assert loaded.tz.key == "America/New_York"
    assert loaded.provider.name == "anthropic"
    assert loaded.provider.api_key_env == "ANTHROPIC_API_KEY"
    assert loaded.synthesis.model == "claude-sonnet-5-5"
    assert loaded.synthesis.effort is Effort.MEDIUM
    assert loaded.synthesis.max_output_tokens == 4000
    assert loaded.budget.currency == "USD"
    assert loaded.budget.monthly_limit == Decimal("15.00")


def test_the_real_data_setting_is_off() -> None:
    # M1: no real data reaches a model. Turning this on is an M2 change by the owner.
    assert load_settings().real_data.screen_and_synthesise is False
    assert SHIPPED["real_data"] == {"screen_and_synthesise": False}


def test_no_screening_arm_is_selected_yet() -> None:
    loaded = load_settings()
    assert loaded.screening.classifier is None
    assert loaded.screening.threshold is None


def test_prices_are_exact_decimals_for_the_synthesis_model() -> None:
    loaded = load_settings()
    assert loaded.synthesis_prices.input == Decimal("2.00")
    assert loaded.synthesis_prices.output == Decimal("10.00")
    assert isinstance(loaded.synthesis_prices.input, Decimal)


def test_a_price_written_as_a_decimal_fraction_is_read_exactly(tmp_path: Path) -> None:
    loaded = load_changed(
        tmp_path, put("price_table", "models", "claude-sonnet-5-5", "input", value=0.10)
    )
    assert loaded.synthesis_prices.input == Decimal("0.10")


def test_the_environment_variable_can_point_at_another_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "settings.yaml").write_text(
        yaml.safe_dump({**SHIPPED, "timezone": "Europe/Dublin"}), encoding="utf-8"
    )
    monkeypatch.setenv(settings_module.CONFIG_ENV, str(tmp_path))
    assert load_settings().timezone == "Europe/Dublin"


def test_settings_cannot_be_changed_after_loading() -> None:
    loaded = load_settings()
    with pytest.raises(Exception, match="frozen"):
        loaded.real_data.screen_and_synthesise = True


# --- The prompt field allow-list -----------------------------------------------------------


def test_the_allow_list_is_the_one_the_rfc_and_adr_016_state() -> None:
    fields = load_settings().prompt_fields
    assert set(fields.ai_briefing) == {
        "item_id",
        "headline",
        "summary",
        "why_it_matters",
        "class",
        "confidence",
    }
    assert set(fields.calendar) == {"item_id", "title", "start", "end", "all_day"}
    assert set(fields.purchases) == {
        "item_id",
        "name",
        "priority",
        "quantity_to_buy",
        "line_total",
        "planned_month",
    }
    assert fields.for_source("calendar") == fields.calendar
    with pytest.raises(KeyError):
        fields.for_source("email")


@pytest.mark.parametrize(
    ("source", "field"),
    [
        ("ai_briefing", "evidence"),
        ("ai_briefing", "url"),
        ("ai_briefing", "story_id"),
        ("calendar", "description"),
        ("calendar", "attendees"),
        ("calendar", "location"),
        ("calendar", "calendar_label"),
        ("purchases", "account_id"),
        ("purchases", "transactions"),
    ],
)
def test_a_field_outside_the_known_set_cannot_be_allowed(
    tmp_path: Path, source: str, field: str
) -> None:
    def change(data: dict[str, Any]) -> None:
        data["prompt_fields"][source].append(field)

    message = refused(tmp_path, change)
    assert "may not enter a prompt" in message
    assert field in message


@pytest.mark.parametrize("source", ["ai_briefing", "calendar", "purchases"])
def test_item_id_cannot_be_left_out(tmp_path: Path, source: str) -> None:
    def change(data: dict[str, Any]) -> None:
        data["prompt_fields"][source].remove("item_id")

    assert "must include item_id" in refused(tmp_path, change)


def test_an_allow_list_may_be_narrowed(tmp_path: Path) -> None:
    loaded = load_changed(tmp_path, put("prompt_fields", "purchases", value=["item_id", "name"]))
    assert loaded.prompt_fields.purchases == ["item_id", "name"]


def test_a_source_cannot_be_added_to_the_allow_list(tmp_path: Path) -> None:
    message = refused(tmp_path, put("prompt_fields", "email", value=["item_id", "subject"]))
    assert "prompt_fields.email" in message


# --- Refusals: unknown key, missing key, wrong type -------------------------------------------


@pytest.mark.parametrize(
    ("path", "where"),
    [
        (("recipients",), "recipients"),
        (("provider", "api_key"), "provider.api_key"),
        (("synthesis", "temperature"), "synthesis.temperature"),
        (("synthesis", "tools"), "synthesis.tools"),
        (("budget", "override"), "budget.override"),
        (("real_data", "force"), "real_data.force"),
    ],
)
def test_an_unknown_key_is_refused_and_named(
    tmp_path: Path, path: tuple[str, ...], where: str
) -> None:
    message = refused(tmp_path, put(*path, value="x"))
    assert where in message
    assert "Extra inputs are not permitted" in message


@pytest.mark.parametrize(
    "path",
    [
        ("schema",),
        ("timezone",),
        ("real_data",),
        ("real_data", "screen_and_synthesise"),
        ("prompt_fields",),
        ("prompt_fields", "calendar"),
        ("provider", "api_key_env"),
        ("synthesis", "model"),
        ("synthesis", "effort"),
        ("synthesis", "max_output_tokens"),
        ("price_table", "verified_on"),
        ("price_table", "sources"),
        ("budget", "monthly_limit"),
        ("screening", "classifier"),
        ("screening", "threshold"),
    ],
)
def test_a_missing_key_is_refused_and_named(tmp_path: Path, path: tuple[str, ...]) -> None:
    message = refused(tmp_path, drop(*path))
    assert ".".join(path) in message
    assert "Field required" in message


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("real_data", "screen_and_synthesise"), "false"),
        (("real_data", "screen_and_synthesise"), 0),
        (("synthesis", "max_output_tokens"), "4000"),
        (("synthesis", "max_output_tokens"), 0),
        (("synthesis", "effort"), "maximum"),
        (("synthesis", "model"), 5),
        (("prompt_fields", "calendar"), "title"),
        (("budget", "monthly_limit"), "fifteen"),
        (("budget", "monthly_limit"), -1),
        (("budget", "monthly_limit"), 0),
        (("price_table", "verified_on"), "last month"),
        (("price_table", "sources"), []),
        (("provider", "api_key_env"), "not a variable name"),
        (("screening", "threshold"), 1.5),
        (("timezone",), 5),
    ],
)
def test_a_wrong_type_or_value_is_refused_and_named(
    tmp_path: Path, path: tuple[str, ...], value: Any
) -> None:
    message = refused(tmp_path, put(*path, value=value))
    assert ".".join(path) in message


def test_a_refusal_does_not_echo_the_value_from_the_file(tmp_path: Path) -> None:
    # If someone pastes a secret into the wrong field, the error must not repeat it.
    secret = PASTED_KEY
    message = refused(tmp_path, put("provider", "api_key_env", value=secret))
    assert "provider.api_key_env" in message
    assert secret not in message


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (put("schema", value="settings.v2"), "expected schema"),
        (put("timezone", value="Mars/Olympus"), "unknown time zone"),
        (put("provider", "name", value="openai"), "one supported provider"),
        (put("budget", "currency", value="EUR"), "in USD"),
        (put("synthesis", "model", value="claude-opus-5-5"), "no price is recorded"),
    ],
)
def test_an_inconsistent_configuration_is_refused(
    tmp_path: Path, change: Change, expected: str
) -> None:
    assert expected in refused(tmp_path, change)


@pytest.mark.parametrize("model", ["claude-fable-5-2", "claude-mythos-5-2"])
def test_a_covered_model_is_refused_even_with_a_price(tmp_path: Path, model: str) -> None:
    # ADR-005 decision 4.
    def change(data: dict[str, Any]) -> None:
        data["synthesis"]["model"] = model
        data["price_table"]["models"][model] = {"input": 1.0, "output": 1.0}

    assert "Covered Model" in refused(tmp_path, change)


def test_real_data_cannot_be_turned_on_before_a_screening_arm_is_selected(
    tmp_path: Path,
) -> None:
    message = refused(tmp_path, put("real_data", "screen_and_synthesise", value=True))
    assert "until a screening classifier and threshold are selected" in message

    def only_classifier(data: dict[str, Any]) -> None:
        data["real_data"]["screen_and_synthesise"] = True
        data["screening"]["classifier"] = "example-classifier"

    assert "until a screening classifier" in refused(tmp_path, only_classifier)


def test_real_data_can_be_turned_on_once_both_are_selected(tmp_path: Path) -> None:
    def change(data: dict[str, Any]) -> None:
        data["real_data"]["screen_and_synthesise"] = True
        data["screening"] = {"classifier": "example-classifier", "threshold": 0.5}

    assert load_changed(tmp_path, change).real_data.screen_and_synthesise is True


@pytest.mark.parametrize("content", ["", "- a\n- b\n", "just text", "a: [unclosed"])
def test_a_file_that_is_not_a_mapping_is_refused(tmp_path: Path, content: str) -> None:
    target = tmp_path / "settings.yaml"
    target.write_text(content, encoding="utf-8")
    with pytest.raises(SettingsError):
        load_settings(target)


def test_a_missing_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SettingsError, match="cannot read the settings"):
        load_settings(tmp_path / "settings.yaml")


# --- No credential and no directory in config/ ---------------------------------------------

# A whole word of a field name: "api_key" and "token" match, "max_output_tokens" does not.
SECRET_KEY = re.compile(r"(^|_)(key|token|secret|password|credential)(_|$)", re.IGNORECASE)
SECRET_VALUE = re.compile(r"(sk-[A-Za-z0-9-]{8,}|Bearer\s+\S+|[A-Za-z0-9+/_-]{32,})")


def leaves(node: Any, path: tuple[str, ...] = ()) -> list[tuple[tuple[str, ...], Any]]:
    if isinstance(node, dict):
        return [leaf for key, value in node.items() for leaf in leaves(value, (*path, str(key)))]
    if isinstance(node, list):
        return [leaf for value in node for leaf in leaves(value, path)]
    return [(path, node)]


def config_files() -> list[Path]:
    return sorted(p for p in CONFIG.rglob("*") if p.is_file())


def test_settings_yaml_is_the_only_configuration_file() -> None:
    assert [p.relative_to(CONFIG).as_posix() for p in config_files()] == ["settings.yaml"]


@pytest.mark.parametrize("path", config_files(), ids=lambda p: p.name)
def test_no_configuration_file_contains_a_credential_field(path: Path) -> None:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    for where, value in leaves(data):
        key = where[-1]
        if SECRET_KEY.search(key):
            # The only such field names an environment variable; it never holds a value.
            assert key.endswith("_env"), ".".join(where)
            assert re.fullmatch(r"[A-Z][A-Z0-9_]*", str(value)), ".".join(where)
        if isinstance(value, str) and not value.startswith("https://"):
            assert not SECRET_VALUE.search(value), ".".join(where)


@pytest.mark.parametrize("path", config_files(), ids=lambda p: p.name)
def test_no_configuration_file_contains_a_directory_or_an_address(path: Path) -> None:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    for where, value in leaves(data):
        if not isinstance(value, str):
            continue
        if where[:2] == ("price_table", "sources"):
            assert value.startswith("https://platform.claude.com/"), value
            continue
        assert "/" not in value or where == ("timezone",), ".".join(where)
        assert "\\" not in value, ".".join(where)
        assert "://" not in value, ".".join(where)


def test_the_credential_check_would_catch_a_pasted_key() -> None:
    # The check above is only worth having if it fails on the thing it guards against.
    assert SECRET_VALUE.search(PASTED_KEY)
    assert SECRET_KEY.search("api_key")
    assert not "api_key".endswith("_env")
    assert not SECRET_VALUE.search("claude-sonnet-5-5")
    assert not SECRET_VALUE.search("ANTHROPIC_API_KEY")
    assert SECRET_KEY.search("projectbudget_token")
    assert SECRET_KEY.search("password")
    assert not SECRET_KEY.search("max_output_tokens")
