"""What a model call costs, the most it could cost, and what may still be spent (ADR-005
decision 6). Ported from AI Briefing's budget and pricing modules.

A call is refused when its worst-case cost would pass either of two limits. The monthly
limit is the figure in ``config/``. The day's allowance stops one bad day, a retry loop
for example, from using up the rest of the month: it is what was left of the month when
the day began, shared equally over the days that remain, today included.

Both are worked out from the recorded calls alone, so there is no counter to drift.
Months and days are calendar periods in UTC.

Every amount is an exact decimal in US dollars.
"""

import calendar
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import Engine, select

from ultra_instinct.settings import TOKENS_PER_PRICE_UNIT, Prices
from ultra_instinct.storage import database, schema

MONTHLY = "monthly_limit"
DAILY = "daily_allowance"

# Tokens the provider adds around a request that its text does not account for: message
# framing and the instructions that enforce the output schema. Deliberately generous.
REQUEST_OVERHEAD_TOKENS = 1_000


@dataclass(frozen=True)
class Usage:
    """Tokens as the provider reports them. The three input figures do not overlap."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0

    @property
    def prompt_tokens(self) -> int:
        """Every token sent: uncached, read from a cache and written to one."""
        return self.input_tokens + self.cache_read_input_tokens + self.cache_creation_input_tokens


def cost(prices: Prices, usage: Usage) -> Decimal:
    """The cost of a call, exactly.

    Every prompt token is charged at the input price. The client asks for no caching, so
    the provider should report no cached tokens; if it ever did, this is the plain price.
    """
    total = usage.prompt_tokens * prices.input + usage.output_tokens * prices.output
    return total / TOKENS_PER_PRICE_UNIT


def prompt_token_ceiling(*texts: str) -> int:
    """An upper bound on the tokens a request's text can come to.

    A token is at least one byte of UTF-8, so the byte count cannot be exceeded. It is
    usually three or four times too high, which is the safe direction for a check that
    must not let a call through on an optimistic guess.
    """
    return sum(len(text.encode("utf-8")) for text in texts) + REQUEST_OVERHEAD_TOKENS


def worst_case_cost(prices: Prices, prompt_tokens: int, max_output_tokens: int) -> Decimal:
    """The most a call can cost: the whole prompt, and the full output limit used."""
    return cost(prices, Usage(input_tokens=prompt_tokens, output_tokens=max_output_tokens))


@dataclass(frozen=True)
class Spend:
    """What has been spent, and what may still be."""

    month_to_date: Decimal
    today: Decimal
    monthly_limit: Decimal
    daily_allowance: Decimal

    @property
    def left_this_month(self) -> Decimal:
        return self.monthly_limit - self.month_to_date

    @property
    def left_today(self) -> Decimal:
        return self.daily_allowance - self.today

    def refusal(self, worst_case: Decimal) -> str | None:
        """Why a call that could cost ``worst_case`` must not be made, or ``None``."""
        if self.month_to_date + worst_case > self.monthly_limit:
            return MONTHLY
        if self.today + worst_case > self.daily_allowance:
            return DAILY
        return None


def _spent_since(engine: Engine, start: datetime) -> Decimal:
    calls = schema.model_calls
    with database.reading(engine) as connection:
        costs = connection.execute(
            select(calls.c.cost_usd).where(calls.c.created_at >= start)
        ).scalars()
        return sum(costs, Decimal(0))


def daily_allowance(monthly_limit: Decimal, spent_before_today: Decimal, now: datetime) -> Decimal:
    """The most that may be spent today."""
    moment = now.astimezone(UTC)
    days_in_month = calendar.monthrange(moment.year, moment.month)[1]
    days_left = days_in_month - moment.day + 1  # today counts
    return max(monthly_limit - spent_before_today, Decimal(0)) / days_left


def current_spend(engine: Engine, monthly_limit: Decimal, now: datetime) -> Spend:
    """This month's and today's recorded spend, with the limits that apply now."""
    if now.tzinfo is None:
        raise ValueError("the time must have a time zone")
    moment = now.astimezone(UTC)
    midnight = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    month = _spent_since(engine, midnight.replace(day=1))
    today = _spent_since(engine, midnight)
    return Spend(
        month_to_date=month,
        today=today,
        monthly_limit=monthly_limit,
        daily_allowance=daily_allowance(monthly_limit, month - today, moment),
    )
