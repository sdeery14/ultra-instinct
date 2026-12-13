"""Loading ``config/settings.yaml`` into typed, validated settings (ADR-002, ADR-005).

The file holds what may enter a prompt, the model, its prices, the budget, and the switch
that keeps real data away from a model. It holds no credential and no directory: those
come from the environment at run time.

Money is held as exact decimals. A price in the file such as ``0.10`` is read from its
written form, not from a binary float. The pattern is AI Briefing's ``llm/config.py``.
"""

import os
import re
from datetime import date
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

SCHEMA = "settings.v1"
CONFIG_ENV = "ULTRA_INSTINCT_CONFIG"
TOKENS_PER_PRICE_UNIT = 1_000_000  # prices are per million tokens

# Every field a source's items have that could be named in the allow-list. A name outside
# these sets is refused, so widening what enters a prompt takes a change here as well as
# in ``config/``. The AI Briefing set is exactly the six fields its ADR-016 permits.
KNOWN_PROMPT_FIELDS: dict[str, frozenset[str]] = {
    "ai_briefing": frozenset(
        {"item_id", "headline", "summary", "why_it_matters", "class", "confidence"}
    ),
    "calendar": frozenset({"item_id", "title", "start", "end", "all_day"}),
    # Per item: its name and order, the amounts a recommendation needs (D9), and
    # ProjectBudget's own results for it. The model reasons from these; it does not
    # compute affordability (RFC section 5.2).
    "purchases": frozenset(
        {
            "item_id",
            "name",
            "priority",
            "quantity_to_buy",
            "line_total",
            "planned_month",
            "on_order",
            "unpriced",
            "blocked",
            "stale",
        }
    ),
    # For the purchases section as a whole: ProjectBudget's totals and what it says is
    # available to spend. No account identifier and no transaction-level record.
    "purchases_summary": frozenset(
        {"total_to_buy", "total_is_lower_bound", "committed", "available_budget"}
    ),
}

# Lists of items, where each item needs an identifier so that a note can cite it.
ITEM_SOURCES = frozenset({"ai_briefing", "calendar", "purchases"})

# ADR-005, decision 4: these families require longer retention and are not used.
EXCLUDED_MODEL_PREFIXES = ("claude-fable", "claude-mythos")


class SettingsError(ValueError):
    """``settings.yaml`` is missing, malformed, or inconsistent."""


class Effort(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


def _exact(value: Any) -> Any:
    # YAML reads 0.10 as a float and 15 as an integer. A float's shortest decimal form is
    # the number that was written. A boolean is an integer in Python and is not an amount.
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        return Decimal(repr(value))
    if isinstance(value, int):
        return Decimal(value)
    return value


Money = Annotated[Decimal, BeforeValidator(_exact), Field(ge=0)]
EnvName = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]*$", max_length=64)]


class _Settings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class RealData(_Settings):
    screen_and_synthesise: bool


class PromptFields(_Settings):
    """The only fields of each source that may enter a prompt."""

    ai_briefing: list[str]
    calendar: list[str]
    purchases: list[str]
    purchases_summary: list[str]

    @model_validator(mode="after")
    def _only_known_fields(self) -> Self:
        for source, known in KNOWN_PROMPT_FIELDS.items():
            fields: list[str] = getattr(self, source)
            unknown = sorted(set(fields) - known)
            if unknown:
                # The names are not repeated: this message must not echo the file.
                raise ValueError(
                    f"prompt_fields.{source} names {len(unknown)} field(s) that may not "
                    "enter a prompt"
                )
            if len(set(fields)) != len(fields):
                raise ValueError(f"prompt_fields.{source} lists a field twice")
            if source in ITEM_SOURCES and "item_id" not in fields:
                raise ValueError(f"prompt_fields.{source} must include item_id")
        return self

    def for_source(self, source: str) -> list[str]:
        if source not in KNOWN_PROMPT_FIELDS:
            raise KeyError(source)
        fields: list[str] = getattr(self, source)
        return fields


class Provider(_Settings):
    name: str
    api_key_env: EnvName


class Synthesis(_Settings):
    model: str = Field(min_length=1)
    effort: Effort = Field(strict=False)
    max_output_tokens: int = Field(gt=0)


class Prices(_Settings):
    """US dollars per million tokens."""

    input: Money
    output: Money


class PriceTable(_Settings):
    verified_on: date = Field(strict=False)
    sources: list[str] = Field(min_length=1)
    models: dict[str, Prices]


class Budget(_Settings):
    currency: str
    monthly_limit: Money

    @field_validator("monthly_limit")
    @classmethod
    def _is_positive(cls, value: Decimal) -> Decimal:
        if value <= 0:
            raise ValueError("the monthly limit must be more than zero")
        return value


class Screening(_Settings):
    """Placeholders until M2 selects a screening arm (RFC section 7)."""

    classifier: str | None
    threshold: float | None = Field(ge=0, le=1)


class Settings(_Settings):
    schema_: str = Field(alias="schema")
    timezone: str
    real_data: RealData
    prompt_fields: PromptFields
    provider: Provider
    synthesis: Synthesis
    price_table: PriceTable
    budget: Budget
    screening: Screening

    @field_validator("timezone")
    @classmethod
    def _is_a_time_zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ValueError("not a known IANA time zone") from error
        return value

    @model_validator(mode="after")
    def _is_consistent(self) -> Self:
        if self.schema_ != SCHEMA:
            raise ValueError(f"expected schema {SCHEMA!r}")
        if self.provider.name != "anthropic":
            raise ValueError("the one supported provider is anthropic (ADR-005)")
        if self.budget.currency != "USD":
            raise ValueError("prices and the budget are in USD")
        model = self.synthesis.model
        if model.startswith(EXCLUDED_MODEL_PREFIXES):
            raise ValueError(
                "the synthesis model is a Covered Model and is not used without a new ADR (ADR-005)"
            )
        if model not in self.price_table.models:
            raise ValueError("no price is recorded for the synthesis model")
        if self.real_data.screen_and_synthesise and (
            self.screening.classifier is None or self.screening.threshold is None
        ):
            raise ValueError(
                "real data cannot be screened and synthesised until a screening "
                "classifier and threshold are selected (RFC section 7.4)"
            )
        return self

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @property
    def synthesis_prices(self) -> Prices:
        return self.price_table.models[self.synthesis.model]


def config_directory() -> Path:
    """``ULTRA_INSTINCT_CONFIG``, else ``config/`` in the source checkout."""
    override = os.environ.get(CONFIG_ENV)
    return Path(override) if override else Path(__file__).resolve().parents[2] / "config"


_PLAIN_KEY = re.compile(r"[a-z][a-z_]{0,23}")


def _where(loc: tuple[int | str, ...]) -> str:
    """The dotted path of a problem, with nothing in it that was copied from the file.

    A path is made of key names, and a key name is text from the file too. A model name
    under ``price_table.models`` is replaced by a placeholder. Any other key is shown only
    if it is short and made of lower-case letters and underscores, as every real key is;
    anything else, such as a key pasted into the wrong place, is not repeated.
    """
    parts: list[str] = []
    for index, part in enumerate(loc):
        if isinstance(part, int):
            parts.append(str(part))
        elif loc[:index] == ("price_table", "models"):
            parts.append("<model>")
        elif _PLAIN_KEY.fullmatch(part):
            parts.append(part)
        else:
            parts.append("<key not shown>")
    return ".".join(parts) or "(the file)"


def _describe(error: ValidationError) -> str:
    """One line per problem, naming the key. Never echoes a value from the file.

    Pydantic's own messages describe the expected type and do not quote the input, and
    ``include_input=False`` leaves the input out. The validators in this module raise
    messages that contain no value either, and :func:`_where` keeps file text out of the
    path. A test holds every refusal to that.
    """
    return "; ".join(
        f"{_where(problem['loc'])}: {problem['msg']}"
        for problem in error.errors(include_input=False, include_url=False)
    )


def load_settings(path: str | os.PathLike[str] | None = None) -> Settings:
    target = Path(path) if path is not None else config_directory() / "settings.yaml"
    # Neither failure quotes the file: a parser error would include the offending line.
    try:
        text = target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise SettingsError(
            f"cannot read the settings {target.name}: {type(error).__name__}"
        ) from None
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        where = f" at line {mark.line + 1}" if mark is not None else ""
        raise SettingsError(f"{target.name} is not valid YAML{where}") from None
    if not isinstance(data, dict):
        raise SettingsError(f"{target.name}: expected a mapping")
    try:
        return Settings.model_validate(data)
    except ValidationError as error:
        # Not chained: the validation error's own text includes the input it rejected.
        raise SettingsError(f"{target.name} is not valid: {_describe(error)}") from None
