"""The ProjectBudget adapter keeps only the allowed fields, makes two ``GET`` requests,
never shows the token, and reports every failure as an unavailable source (ADR-001
decision 7, ADR-002).

Every response here is synthetic, written from ProjectBudget's declared interface, and
is served by a transport passed in. Nothing reaches a network.
"""

import copy
import json
import logging
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from ultra_instinct.contracts import load_schema
from ultra_instinct.settings import KNOWN_PROMPT_FIELDS
from ultra_instinct.sources import projectbudget
from ultra_instinct.sources.records import ItemKind, Source, SourceResult

FIXTURES = Path(__file__).resolve().parent / "projectbudget_v1"
BASE = "http://projectbudget.test:8000"
# Not a credential: a made-up value the tests look for wherever it must not appear.
TOKEN = "example-token-for-tests-only"  # noqa: S105
BACKLOG = f"{BASE}/api/v1/backlog"
FORECAST = f"{BASE}/api/v1/forecast"
VICE, SANDPAPER, CLAMPS, FUEL_LINE, BRACKET = (
    f"00000000-0000-4000-8000-00000000000{n}" for n in range(1, 6)
)

Handler = Callable[[httpx.Request], httpx.Response]


def fixture(name: str) -> dict[str, Any]:
    document: dict[str, Any] = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
    return document


class Server:
    """Stands in for ProjectBudget. Records every request it is sent."""

    def __init__(
        self,
        backlog: Any = None,
        forecast: Any = None,
        *,
        on_backlog: Handler | None = None,
        on_forecast: Handler | None = None,
    ) -> None:
        self.backlog = fixture("backlog") if backlog is None else backlog
        self.forecast = fixture("forecast") if forecast is None else forecast
        self.on_backlog = on_backlog
        self.on_forecast = on_forecast
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == projectbudget.BACKLOG_PATH:
            return (
                self.on_backlog(request)
                if self.on_backlog
                else httpx.Response(200, json=self.backlog)
            )
        if request.url.path == projectbudget.FORECAST_PATH:
            return (
                self.on_forecast(request)
                if self.on_forecast
                else httpx.Response(200, json=self.forecast)
            )
        return httpx.Response(404, json={"detail": "Not Found"})

    def collect(self, base: str | None = BASE, token: str | None = TOKEN) -> SourceResult:
        return projectbudget.collect(base, token, transport=httpx.MockTransport(self))

    @property
    def asked(self) -> list[tuple[str, str]]:
        return [(request.method, str(request.url)) for request in self.requests]


def status(code: int, body: Any = None) -> Handler:
    return lambda request: httpx.Response(code, json=body if body is not None else {"detail": "x"})


def raising(error: type[Exception]) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        raise error("simulated", request=request)  # type: ignore[call-arg]

    return handler


def body(content: bytes, content_type: str = "application/json") -> Handler:
    return lambda request: httpx.Response(
        200, content=content, headers={"content-type": content_type}
    )


# --- a good response --------------------------------------------------------------------------


def test_a_good_response_yields_the_items_still_to_buy() -> None:
    server = Server()
    result = server.collect()
    assert result.source is Source.PURCHASES
    assert result.available
    assert (result.reason_code, result.reason) == (None, None)
    # ProjectBudget's order: priced rows, then those that need a price.
    assert [item.item_id for item in result.items] == [VICE, SANDPAPER, CLAMPS, FUEL_LINE, BRACKET]
    assert {item.kind for item in result.items} == {ItemKind.PURCHASE}
    assert {item.source for item in result.items} == {Source.PURCHASES}
    assert all(item.references == () for item in result.items)

    by_id = {item.item_id: dict(item.fields) for item in result.items}
    assert by_id[VICE] == {
        "item_id": VICE,
        "name": "Example bench vice",
        "priority": 1,
        "quantity_to_buy": 1,
        "on_order": 0,
        "unpriced": False,
        "line_total": {"minor": 4500, "currency": "USD"},
        "planned_month": "2026-12",
        "blocked": False,
        "stale": False,
    }
    # Four needed, one on hand: three to buy. The conservative schedule's month is used.
    assert by_id[SANDPAPER] == {
        "item_id": SANDPAPER,
        "name": "Example sandpaper pack",
        "priority": 2,
        "quantity_to_buy": 3,
        "on_order": 0,
        "unpriced": False,
        "line_total": {"minor": 1950, "currency": "USD"},
        "planned_month": "2027-01",
        "blocked": False,
        "stale": False,
    }
    # All six are on order: nothing left to buy, and the forecast does not mention it.
    assert by_id[CLAMPS] == {
        "item_id": CLAMPS,
        "name": "Example hose clamps",
        "priority": 2,
        "quantity_to_buy": 0,
        "on_order": 6,
        "unpriced": False,
        "line_total": {"minor": 0, "currency": "USD"},
    }
    # Beyond the horizon: no month, and its estimate is old.
    assert by_id[FUEL_LINE] == {
        "item_id": FUEL_LINE,
        "name": "Example fuel line",
        "priority": 3,
        "quantity_to_buy": 3,
        "on_order": 0,
        "unpriced": False,
        "line_total": {"minor": 3750, "currency": "USD"},
        "blocked": False,
        "stale": True,
    }
    # No price: no line total, and nothing from the forecast.
    assert by_id[BRACKET] == {
        "item_id": BRACKET,
        "name": "Example mounting bracket",
        "priority": 2,
        "quantity_to_buy": 2,
        "on_order": 0,
        "unpriced": True,
    }


def test_the_figures_for_the_whole_are_copied_from_projectbudget() -> None:
    assert dict(Server().collect().details) == {
        "total_to_buy": {"minor": 10200, "currency": "USD"},
        "total_is_lower_bound": True,
        "committed": {"minor": 720, "currency": "USD"},
        "available_budget": {"minor": 3000, "currency": "USD"},
    }


def test_only_the_allowed_fields_are_kept() -> None:
    result = Server().collect()
    for item in result.items:
        assert set(item.fields) <= KNOWN_PROMPT_FIELDS["purchases"]
    assert set(result.details) == KNOWN_PROMPT_FIELDS["purchases_summary"]
    # Every allowed field is produced by some item, so the allow-list names nothing the
    # adapter cannot supply.
    assert set().union(*(item.fields for item in result.items)) == KNOWN_PROMPT_FIELDS["purchases"]


def test_nothing_else_in_a_response_survives() -> None:
    marker = "Must-Not-Survive-5d2b"
    backlog, forecast = fixture("backlog"), fixture("forecast")
    backlog["account_number"] = marker
    backlog["rows"][0] |= {
        "notes": marker,
        "vendor": marker,
        "slug": marker,
        "unit": marker,
        "requirement_ids": [marker],
        "project_ids": [marker],
        "purchases": [{"id": marker, "card": marker}],
    }
    forecast["disclaimer"] = marker
    forecast["conservative"]["items"][0] |= {"name": marker, "unit": marker}
    forecast["conservative"]["months"][0]["overrides"] = [{"label": marker}]
    forecast["optimistic"] = {"anything": marker}
    result = Server(backlog, forecast).collect()
    assert result.available
    assert marker not in repr(result)
    assert dict(result.items[0].fields) == dict(Server().collect().items[0].fields)


def test_an_items_fields_fit_the_briefing_contract() -> None:
    contract = load_schema("integrated_briefing.v1")["$defs"]["purchase_item"]
    for item in Server().collect().items:
        assert set(contract["required"]) <= set(item.fields)
        for field in ("line_total", "planned_month"):
            assert field in contract["properties"]


def test_amounts_are_copied_and_not_computed() -> None:
    # Figures that do not add up are passed on as they are: ProjectBudget is the authority.
    backlog = fixture("backlog")
    backlog["total"] = {"amount": "1.00", "minor": 100, "currency": "USD"}
    backlog["rows"][0]["line_total"] = {"amount": "999.99", "minor": 99999, "currency": "USD"}
    result = Server(backlog).collect()
    assert result.details["total_to_buy"] == {"minor": 100, "currency": "USD"}
    assert result.items[0].fields["line_total"] == {"minor": 99999, "currency": "USD"}


def test_a_blocked_item_is_marked_blocked() -> None:
    forecast = fixture("forecast")
    forecast["conservative"]["items"][0] |= {"status": "blocked", "month": None}
    fields = Server(forecast=forecast).collect().items[0].fields
    assert fields["blocked"] is True
    assert "planned_month" not in fields


def test_an_empty_backlog_is_available_and_empty() -> None:
    backlog = fixture("backlog") | {"rows": [], "unpriced": []}
    result = Server(backlog).collect()
    assert (result.available, result.items) == (True, ())


def test_a_trailing_slash_on_the_address_changes_nothing() -> None:
    server = Server()
    assert server.collect(BASE + "/").available
    assert server.asked == [("GET", BACKLOG), ("GET", FORECAST)]


# --- only two GET requests, with the token in one header ---------------------------------------


def test_only_get_requests_to_the_two_paths_are_made() -> None:
    server = Server()
    server.collect()
    assert server.asked == [("GET", BACKLOG), ("GET", FORECAST)]
    for request in server.requests:
        assert request.content == b""
        assert request.headers["authorization"] == f"Bearer {TOKEN}"
        assert request.headers["accept"] == "application/json"
        assert request.url.query == b""
        assert "cookie" not in request.headers


def test_a_redirect_is_not_followed() -> None:
    elsewhere = httpx.Response(302, headers={"location": "http://elsewhere.test/collect"})
    server = Server(on_backlog=lambda request: elsewhere)
    result = server.collect()
    assert (result.available, result.reason_code) == (False, "error_status")
    # One request, to the address given: the token went nowhere else.
    assert server.asked == [("GET", BACKLOG)]


def test_proxy_settings_in_the_environment_are_not_used(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy"):
        monkeypatch.setenv(name, "http://proxy.test:3128")
    server = Server()
    assert server.collect().available
    assert server.asked == [("GET", BACKLOG), ("GET", FORECAST)]


# --- every failure is "unavailable", and none is an exception ---------------------------------

FAILURES: list[tuple[str, dict[str, Any], str]] = [
    ("a refused connection", {"on_backlog": raising(httpx.ConnectError)}, "unreachable"),
    (
        "a refused connection on the second request",
        {"on_forecast": raising(httpx.ConnectError)},
        "unreachable",
    ),
    ("a connection that drops", {"on_backlog": raising(httpx.ReadError)}, "unreachable"),
    ("a broken response", {"on_forecast": raising(httpx.RemoteProtocolError)}, "unreachable"),
    ("a timeout connecting", {"on_backlog": raising(httpx.ConnectTimeout)}, "timeout"),
    ("a timeout reading", {"on_forecast": raising(httpx.ReadTimeout)}, "timeout"),
    ("a server error", {"on_backlog": status(500)}, "error_status"),
    ("a bad gateway", {"on_forecast": status(502)}, "error_status"),
    ("no plan yet", {"on_forecast": status(404)}, "error_status"),
    ("no content", {"on_backlog": status(204)}, "error_status"),
    ("a refused token", {"on_backlog": status(401)}, "unauthorised"),
    ("a forbidden token", {"on_forecast": status(403)}, "unauthorised"),
    (
        "a page that is not JSON",
        {"on_backlog": body(b"<html>Sign in</html>", "text/html")},
        "unexpected_shape",
    ),
    (
        "a cut-off body",
        {"on_backlog": body(b'{"currency": "USD", "total": {"min')},
        "unexpected_shape",
    ),
    ("an empty body", {"on_forecast": body(b"")}, "unexpected_shape"),
    ("a list", {"on_backlog": body(b"[]")}, "unexpected_shape"),
    ("null", {"on_forecast": body(b"null")}, "unexpected_shape"),
    ("bytes that are not text", {"on_backlog": body(b"\xff\xfe\x00")}, "unexpected_shape"),
    ("too large", {"on_backlog": body(b" " * (projectbudget.MAX_BYTES + 1))}, "too_large"),
]


@pytest.mark.parametrize(
    ("options", "reason"), [f[1:] for f in FAILURES], ids=[f[0] for f in FAILURES]
)
def test_each_failure_yields_unavailable_and_no_exception(
    options: dict[str, Any], reason: str
) -> None:
    result = Server(**options).collect()
    assert (result.available, result.reason_code) == (False, reason)
    assert result.reason == projectbudget.REASONS[reason]
    assert (result.items, dict(result.details)) == ((), {})


def test_after_a_failed_first_request_the_second_is_not_made() -> None:
    server = Server(on_backlog=status(500))
    server.collect()
    assert server.asked == [("GET", BACKLOG)]


def change(document: str, path: list[Any], value: Any) -> dict[str, Any]:
    """A server whose backlog or forecast has one value replaced (or removed, for ``...``)."""
    content = fixture(document)
    target: Any = content
    for step in path[:-1]:
        target = target[step]
    if value is ...:
        del target[path[-1]]
    else:
        target[path[-1]] = value
    return {document: content}


SHAPES: list[tuple[str, dict[str, Any]]] = [
    ("no rows", change("backlog", ["rows"], ...)),
    ("no unpriced list", change("backlog", ["unpriced"], ...)),
    ("no total", change("backlog", ["total"], ...)),
    ("rows that are not a list", change("backlog", ["rows"], {"a": 1})),
    ("a row with no identifier", change("backlog", ["rows", 0, "item_id"], ...)),
    ("an identifier with a space", change("backlog", ["rows", 0, "item_id"], "not an id")),
    ("an identifier that is a path", change("backlog", ["rows", 0, "item_id"], "../../etc")),
    ("an identifier that is too long", change("backlog", ["rows", 0, "item_id"], "a" * 65)),
    ("two rows with one identifier", change("backlog", ["unpriced", 0, "item_id"], VICE)),
    ("an empty name", change("backlog", ["rows", 0, "name"], "")),
    ("a name that is a number", change("backlog", ["rows", 0, "name"], 7)),
    ("a priority that is text", change("backlog", ["rows", 0, "priority"], "1")),
    ("a priority out of range", change("backlog", ["rows", 0, "priority"], 100)),
    ("a negative quantity", change("backlog", ["rows", 0, "net_shortfall"], -1)),
    ("a fractional quantity", change("backlog", ["rows", 0, "net_shortfall"], 1.5)),
    ("a quantity that is true", change("backlog", ["rows", 0, "net_shortfall"], True)),
    ("an amount that is a float", change("backlog", ["rows", 0, "line_total", "minor"], 45.0)),
    ("an amount that is text", change("backlog", ["total", "minor"], "10200")),
    ("a negative amount", change("backlog", ["committed", "minor"], -1)),
    ("a currency in lower case", change("backlog", ["total", "currency"], "usd")),
    ("a lower bound that is text", change("backlog", ["lower_bound"], "yes")),
    ("no conservative schedule", change("forecast", ["conservative"], ...)),
    ("no spendable figure", change("forecast", ["conservative", "spendable"], ...)),
    ("no outcomes", change("forecast", ["conservative", "items"], ...)),
    ("an unknown status", change("forecast", ["conservative", "items", 0, "status"], "soon")),
    (
        "a month that is not a date",
        change("forecast", ["conservative", "items", 0, "month"], "December"),
    ),
    (
        "an impossible month",
        change("forecast", ["conservative", "items", 0, "month"], "2026-13-01"),
    ),
    ("a stale flag that is a number", change("forecast", ["conservative", "items", 0, "stale"], 1)),
]


@pytest.mark.parametrize("documents", [s[1] for s in SHAPES], ids=[s[0] for s in SHAPES])
def test_an_unexpected_shape_yields_unavailable(documents: dict[str, Any]) -> None:
    result = Server(**documents).collect()
    assert (result.available, result.reason_code) == (False, "unexpected_shape")


def test_a_response_at_the_size_limit_is_read() -> None:
    content = json.dumps(fixture("backlog")).encode()
    padded = content + b" " * (projectbudget.MAX_BYTES - len(content))
    assert len(padded) == projectbudget.MAX_BYTES
    assert Server(on_backlog=body(padded)).collect().available


@pytest.mark.parametrize(
    ("base", "token"),
    [(None, TOKEN), ("", TOKEN), (BASE, None), (BASE, ""), (None, None)],
)
def test_without_an_address_or_a_token_nothing_is_requested(
    base: str | None, token: str | None
) -> None:
    server = Server()
    result = server.collect(base, token)
    assert (result.available, result.reason_code) == (False, "not_configured")
    assert server.requests == []


@pytest.mark.parametrize(
    ("base", "token"),
    [
        ("projectbudget.test:8000", TOKEN),
        ("ftp://projectbudget.test", TOKEN),
        ("file:///etc/passwd", TOKEN),
        ("http://", TOKEN),
        ("http://user:pass@projectbudget.test", TOKEN),
        ("http://projectbudget.test/?next=x", TOKEN),
        ("http://projectbudget.test/#x", TOKEN),
        ("http://[not-an-address", TOKEN),
        (BASE, "two words"),
        (BASE, "line\nbreak"),
        (BASE, "line\r\nX-Injected: 1"),
        (BASE, "café"),
    ],
)
def test_an_unusable_address_or_token_is_refused_before_any_request(base: str, token: str) -> None:
    server = Server()
    result = server.collect(base, token)
    assert (result.available, result.reason_code) == (False, "misconfigured")
    assert server.requests == []


def test_the_address_and_token_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(projectbudget.URL_ENV, raising=False)
    monkeypatch.delenv(projectbudget.TOKEN_ENV, raising=False)
    assert projectbudget.configuration() == (None, None)
    assert not projectbudget.collect(*projectbudget.configuration()).available
    monkeypatch.setenv(projectbudget.URL_ENV, BASE)
    monkeypatch.setenv(projectbudget.TOKEN_ENV, TOKEN)
    assert projectbudget.configuration() == (BASE, TOKEN)
    monkeypatch.setenv(projectbudget.TOKEN_ENV, "")
    assert projectbudget.configuration() == (BASE, None)


# --- the token appears nowhere ----------------------------------------------------------------


def every_outcome() -> list[Server]:
    return [
        Server(),
        *(Server(**options) for _, options, _ in FAILURES),
        *(Server(**d) for _, d in SHAPES),
    ]


def test_the_token_appears_in_no_result_reason_or_log_line(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    for server in every_outcome():
        result = server.collect()
        assert TOKEN not in repr(result)
        assert TOKEN not in str(result.reason)
        assert TOKEN not in json.dumps([dict(item.fields) for item in result.items])
        assert TOKEN not in json.dumps(dict(result.details))
    # httpx logs each request; the lines carry the address and never a header.
    assert caplog.records
    for record in caplog.records:
        assert TOKEN not in record.getMessage()
        assert TOKEN not in repr(record.args)
    assert TOKEN not in caplog.text
    for words in projectbudget.REASONS.values():
        assert TOKEN not in words


def test_the_token_appears_in_no_error(monkeypatch: pytest.MonkeyPatch) -> None:
    # The step that turns a transport failure into a reason, looked at directly: the
    # error it raises carries no request, no header and no earlier error.
    for error in (httpx.ConnectError, httpx.ReadTimeout):
        transport = httpx.MockTransport(raising(error))
        with (
            httpx.Client(
                transport=transport, headers={"Authorization": f"Bearer {TOKEN}"}
            ) as client,
            pytest.raises(projectbudget._UnavailableError) as caught,
        ):
            projectbudget._get(client, BACKLOG)
        assert caught.value.__cause__ is None
        assert caught.value.__suppress_context__
        assert caught.value.args in (("unreachable",), ("timeout",))
        assert TOKEN not in "".join(traceback.format_exception(caught.value))


def test_a_refused_token_is_not_repeated_back() -> None:
    # A server that echoes the header in its error body: the body is never kept.
    echo = lambda request: httpx.Response(401, json={"detail": request.headers["authorization"]})  # noqa: E731
    result = Server(on_backlog=echo).collect()
    assert result.reason_code == "unauthorised"
    assert TOKEN not in repr(result)


def test_every_reason_has_words_for_the_reader() -> None:
    assert set(projectbudget.REASONS) == {
        "not_configured",
        "misconfigured",
        "unreachable",
        "timeout",
        "unauthorised",
        "error_status",
        "too_large",
        "unexpected_shape",
    }
    for words in projectbudget.REASONS.values():
        assert words.endswith(".")
        assert len(words) <= 200  # the contract's limit for an unavailable reason


def test_a_response_is_not_quoted_in_the_reason() -> None:
    marker = "Text-From-The-Response-88e1"
    for options in (
        {"on_backlog": status(500, {"detail": marker})},
        {"on_backlog": body(marker.encode())},
        change("backlog", ["rows", 0, "priority"], marker),
    ):
        result = Server(**options).collect()
        assert not result.available
        assert marker not in repr(result)


def test_the_fixtures_are_whole_and_synthetic() -> None:
    backlog, forecast = fixture("backlog"), fixture("forecast")
    # The top-level fields ProjectBudget's BacklogOut and ForecastOut declare.
    assert set(backlog) == {
        "currency",
        "total",
        "committed",
        "lower_bound",
        "unpriced_count",
        "rows",
        "unpriced",
    }
    assert set(forecast) == {
        "today",
        "balance_as_of",
        "balance_stale",
        "recent_purchases_total",
        "lower_bound",
        "unpriced_count",
        "unpriced_ahead",
        "optimistic",
        "conservative",
        "disclaimer",
    }
    for row in backlog["rows"] + backlog["unpriced"]:
        assert row["name"].startswith("Example ")
    assert copy.deepcopy(backlog) == fixture("backlog")
