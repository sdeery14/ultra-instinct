"""The ProjectBudget adapter: reads the backlog and the forecast and returns what is still
to buy as items (ADR-001 decision 7, ADR-002).

It makes two requests, both ``GET``: ``/api/v1/backlog`` and ``/api/v1/forecast``. The
address and a read-only bearer token come from the environment. The token is sent in the
``Authorization`` header and appears nowhere else: not in a result, a reason, a log line
or an error.

**ProjectBudget is the authority for every amount.** The adapter copies its figures and
computes nothing with them (RFC section 5.2).

**Only the allow-listed fields are kept** (owner decision D9): per item, its name and
order, how many are still to buy, the line total, the month the forecast places it in,
and ProjectBudget's own flags for it; for the whole, the totals and what is available to
spend. Projects, requirements, notes, unit prices, stock counts and purchase records are
read past and dropped.

A refused connection, a timeout, an error status, a response that is too large or one
that does not have the documented shape makes the source unavailable, with a reason.
That is not an error: the briefing is degraded and says so. ``collect`` raises nothing
for any of them.
"""

import os
from datetime import date
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ultra_instinct.sources.records import Item, ItemKind, Source, SourceResult, unavailable

URL_ENV = "ULTRA_INSTINCT_PROJECTBUDGET_URL"
# The variable's name, not a credential.
TOKEN_ENV = "ULTRA_INSTINCT_PROJECTBUDGET_TOKEN"  # noqa: S105

BACKLOG_PATH = "/api/v1/backlog"
FORECAST_PATH = "/api/v1/forecast"

NOT_CONFIGURED = "not_configured"
MISCONFIGURED = "misconfigured"
UNREACHABLE = "unreachable"
TIMEOUT = "timeout"
UNAUTHORISED = "unauthorised"
ERROR_STATUS = "error_status"
TOO_LARGE = "too_large"
UNEXPECTED_SHAPE = "unexpected_shape"

# What the reader is told. None of these quotes a response, an address or the token.
REASONS = {
    NOT_CONFIGURED: "ProjectBudget's address or token is not configured.",
    MISCONFIGURED: "ProjectBudget's address or token is not in a usable form.",
    UNREACHABLE: "ProjectBudget could not be reached.",
    TIMEOUT: "ProjectBudget did not answer in time.",
    UNAUTHORISED: "ProjectBudget did not accept the token.",
    ERROR_STATUS: "ProjectBudget answered with an error.",
    TOO_LARGE: "ProjectBudget's answer was too large to be one.",
    UNEXPECTED_SHAPE: "ProjectBudget's answer was not in the documented form.",
}

TIMEOUT_SECONDS = 10.0
# A backlog of a thousand rows is well under this.
MAX_BYTES = 2_000_000


class _UnavailableError(Exception):
    """Carries a reason code out of the request and parsing steps. Never leaves this module."""

    def __init__(self, reason_code: str) -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code


# --- the documented shapes, as far as this adapter reads them ----------------------------------
#
# Written from ProjectBudget's API schemas (BacklogOut, ForecastOut). Fields not named
# here are ignored, which is how everything outside the allow-list is dropped.


class _Shape(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, frozen=True)


class _Money(_Shape):
    minor: int = Field(ge=0)
    currency: str = Field(pattern=r"^[A-Z]{3}$")

    def copied(self) -> dict[str, Any]:
        return {"minor": self.minor, "currency": self.currency}


class _Row(_Shape):
    item_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
    name: str = Field(min_length=1)
    priority: int = Field(ge=0, le=99)
    net_shortfall: int = Field(ge=0)
    on_order: int = Field(ge=0)
    line_total: _Money | None


class _Backlog(_Shape):
    total: _Money
    committed: _Money
    lower_bound: bool
    rows: list[_Row]
    unpriced: list[_Row]


class _Outcome(_Shape):
    item_id: str
    status: Literal["scheduled", "beyond_horizon", "not_fundable", "blocked"]
    month: date | None
    stale: bool


class _Schedule(_Shape):
    spendable: _Money
    items: list[_Outcome]


class _Forecast(_Shape):
    # The schedule with the contingency applied: the cautious one of the two.
    conservative: _Schedule


# --- reading -----------------------------------------------------------------------------------


def configuration() -> tuple[str | None, str | None]:
    """The address and the token from the environment; ``None`` for one that is not set."""
    return os.environ.get(URL_ENV) or None, os.environ.get(TOKEN_ENV) or None


def _usable(base_url: str, token: str) -> bool:
    try:
        parts = urlsplit(base_url)
        usable_address = (
            parts.scheme in ("http", "https")
            and bool(parts.hostname)
            and parts.username is None
            and parts.password is None
            and not parts.query
            and not parts.fragment
        )
    except ValueError:
        return False
    # A header value: visible ASCII, no spaces or line breaks.
    return usable_address and token.isascii() and token.isprintable() and " " not in token


def _get(client: httpx.Client, url: str) -> bytes:
    """One ``GET``; the body, or ``_UnavailableError``. At most one byte past the limit is kept."""
    try:
        with client.stream("GET", url) as response:
            if response.status_code in (401, 403):
                raise _UnavailableError(UNAUTHORISED)
            if response.status_code != 200:  # a redirect is not followed and counts as this
                raise _UnavailableError(ERROR_STATUS)
            body = bytearray()
            for chunk in response.iter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:
                    raise _UnavailableError(TOO_LARGE)
            return bytes(body)
    except httpx.TimeoutException:
        raise _UnavailableError(TIMEOUT) from None
    except (httpx.HTTPError, httpx.InvalidURL):
        # A refused connection, a failed name lookup, a broken response. `from None`
        # keeps the request, and with it the header, out of any traceback.
        raise _UnavailableError(UNREACHABLE) from None


def _parse[T: _Shape](shape: type[T], body: bytes) -> T:
    try:
        return shape.model_validate_json(body)
    except ValidationError:
        # The error would quote the response; only the fact is kept.
        raise _UnavailableError(UNEXPECTED_SHAPE) from None


def _item(row: _Row, *, unpriced: bool, outcome: _Outcome | None) -> Item:
    fields: dict[str, Any] = {
        "item_id": row.item_id,
        "name": row.name,
        "priority": row.priority,
        "quantity_to_buy": row.net_shortfall,
        "on_order": row.on_order,
        "unpriced": unpriced,
    }
    if row.line_total is not None:
        fields["line_total"] = row.line_total.copied()
    # What the forecast says of the item, when it says anything: an item with nothing
    # left to buy, or with no price, is not in it.
    if outcome is not None:
        if outcome.status == "scheduled" and outcome.month is not None:
            fields["planned_month"] = outcome.month.strftime("%Y-%m")
        fields["blocked"] = outcome.status == "blocked"
        fields["stale"] = outcome.stale
    return Item(item_id=row.item_id, source=Source.PURCHASES, kind=ItemKind.PURCHASE, fields=fields)


def collect(
    base_url: str | None,
    token: str | None,
    *,
    transport: httpx.BaseTransport | None = None,
) -> SourceResult:
    """What is still to buy as items, or the source as unavailable. Raises nothing for a
    source that cannot be read.

    Available: the backlog's rows in ProjectBudget's order, priced rows first and then
    those that need a price; and in ``details`` the four figures for the whole:
    ``total_to_buy``, ``total_is_lower_bound``, ``committed`` and ``available_budget``.

    ``transport`` replaces the network in tests. Redirects are not followed, and proxy
    settings in the environment are not used, so the token goes only to the address given.
    """

    def no(reason_code: str) -> SourceResult:
        return unavailable(Source.PURCHASES, reason_code, REASONS[reason_code])

    if not base_url or not token:
        return no(NOT_CONFIGURED)
    if not _usable(base_url, token):
        return no(MISCONFIGURED)
    base = base_url.rstrip("/")
    try:
        with httpx.Client(
            transport=transport,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=TIMEOUT_SECONDS,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            backlog = _parse(_Backlog, _get(client, base + BACKLOG_PATH))
            forecast = _parse(_Forecast, _get(client, base + FORECAST_PATH))
        outcomes = {outcome.item_id: outcome for outcome in forecast.conservative.items}
        rows = [(row, False) for row in backlog.rows] + [(row, True) for row in backlog.unpriced]
        return SourceResult(
            Source.PURCHASES,
            available=True,
            items=tuple(
                _item(row, unpriced=unpriced, outcome=outcomes.get(row.item_id))
                for row, unpriced in rows
            ),
            details={
                "total_to_buy": backlog.total.copied(),
                "total_is_lower_bound": backlog.lower_bound,
                "committed": backlog.committed.copied(),
                "available_budget": forecast.conservative.spendable.copied(),
            },
        )
    except _UnavailableError as stopped:
        return no(stopped.reason_code)
    except ValueError:
        # Two rows with one identifier: the documented form does not allow it.
        return no(UNEXPECTED_SHAPE)
