"""The budget check and the model client (ADR-005 decisions 1, 2 and 6; ADR-002).

No test here reaches the network or needs a key. The SDK client is replaced by a fake
that records what it was asked and answers with a response written by hand.
"""

import json
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx2
import pytest
from sqlalchemy import Engine, select

from ultra_instinct.model import budget
from ultra_instinct.model.budget import Spend, Usage
from ultra_instinct.model.client import (
    INVALID_OUTPUT,
    OUTPUT_TRUNCATED,
    CallResult,
    ModelClient,
    ModelClientError,
    sdk_client,
)
from ultra_instinct.settings import Budget, Prices, Settings, load_settings
from ultra_instinct.storage import database, ledger, schema
from ultra_instinct.storage.schema import Cadence, CallPurpose, CallStatus

ROOT = Path(__file__).resolve().parents[2]
SETTINGS = load_settings(ROOT / "config" / "settings.yaml")
PRICES = Prices(input=Decimal("2.00"), output=Decimal("10.00"))
NOW = datetime(2026, 12, 14, 11, 30, tzinfo=UTC)
SYSTEM = "Synthetic system text for a test."
USER = "Synthetic user text for a test: Marker-In-The-Prompt-51aa."
OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["notes"],
    "properties": {"notes": {"type": "array", "items": {"type": "string"}}},
}
ANSWER = {"notes": ["A synthetic note: Marker-In-The-Answer-77c0."]}


class Clock:
    def __init__(self, start: datetime = NOW) -> None:
        self.now = start

    def __call__(self) -> datetime:
        self.now += timedelta(seconds=1)
        return self.now


def message(
    text: str | None = None,
    *,
    stop_reason: str = "end_turn",
    input_tokens: int = 1200,
    output_tokens: int = 300,
    **usage: int,
) -> Any:
    """A response in the shape the SDK returns, written by hand."""
    return SimpleNamespace(
        content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text=json.dumps(ANSWER) if text is None else text),
        ],
        stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens, **usage),
    )


class FakeMessages:
    def __init__(self, answers: list[Any]) -> None:
        self.answers = answers
        self.requests: list[dict[str, Any]] = []

    def create(self, **request: Any) -> Any:
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer


class FakeSdk:
    """Stands in for ``anthropic.Anthropic``. It has ``messages.create`` and nothing
    else: reaching for ``beta``, ``files``, ``batches`` or anything more fails the test."""

    def __init__(self, *answers: Any) -> None:
        self.messages = FakeMessages(list(answers))

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"the client reached for sdk.{name}")

    @property
    def requests(self) -> list[dict[str, Any]]:
        return self.messages.requests


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    engine = database.create_database_engine(tmp_path / "test.sqlite3")
    database.upgrade(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def run(engine: Engine) -> ledger.RunStart:
    return ledger.start_run(
        engine,
        cadence=Cadence.DAILY,
        local_date=date(2026, 12, 14),
        timezone="America/New_York",
        application_version="0.0.0",
        configuration_hash="0" * 64,
        clock=lambda: NOW,
    )


def with_limit(limit: str) -> Settings:
    return SETTINGS.model_copy(
        update={"budget": Budget(currency="USD", monthly_limit=Decimal(limit))}
    )


def call(
    engine: Engine,
    run: ledger.RunStart,
    sdk: FakeSdk,
    *,
    settings: Settings = SETTINGS,
    clock: Clock | None = None,
    user: str = USER,
) -> CallResult:
    client = ModelClient(
        engine=engine, settings=settings, sdk=sdk, clock=clock or Clock(), timer=lambda: 0.0
    )
    return client.call(
        run_id=run.run_id,
        attempt=run.attempt,
        purpose=CallPurpose.SYNTHESIS,
        prompt_version="synthesis.test.1",
        system=SYSTEM,
        user=user,
        output_schema=OUTPUT_SCHEMA,
    )


def recorded(engine: Engine) -> list[dict[str, Any]]:
    with database.reading(engine) as connection:
        rows = connection.execute(select(schema.model_calls).order_by(schema.model_calls.c.id))
        return [dict(row._mapping) for row in rows]


def spend(engine: Engine, *, at: datetime, amount: str) -> None:
    """Record a past call that cost ``amount``, for the budget to find."""
    with engine.begin() as connection:
        run_id = connection.execute(select(schema.runs.c.id)).scalar_one()
        connection.execute(
            schema.model_calls.insert().values(
                run_id=run_id,
                attempt=1,
                purpose="synthesis",
                prompt_version="synthesis.test.1",
                provider="anthropic",
                model="claude-sonnet-5-5",
                effort="medium",
                max_output_tokens=4000,
                request_hash="0" * 64,
                tokens_in=0,
                tokens_out=0,
                cost_usd=Decimal(amount),
                worst_case_usd=Decimal(amount),
                prices_verified_on=date(2026, 11, 21),
                status="succeeded",
                created_at=at,
            )
        )


# --- what a call costs ------------------------------------------------------------------------


def test_the_cost_is_exact() -> None:
    usage = Usage(input_tokens=1200, output_tokens=300)
    # 1200 at $2 and 300 at $10, per million.
    assert budget.cost(PRICES, usage) == Decimal("0.0054")
    assert budget.cost(PRICES, Usage()) == 0
    assert isinstance(budget.cost(PRICES, usage), Decimal)


def test_cached_prompt_tokens_are_charged_as_plain_input() -> None:
    usage = Usage(input_tokens=100, cache_read_input_tokens=200, cache_creation_input_tokens=300)
    assert usage.prompt_tokens == 600
    assert budget.cost(PRICES, usage) == Decimal("0.0012")


def test_the_worst_case_uses_the_output_limit() -> None:
    # The whole prompt, and every output token the limit allows, at the recorded prices.
    assert budget.worst_case_cost(PRICES, 10_000, 4_000) == Decimal("0.06")
    assert budget.worst_case_cost(PRICES, 0, 4_000) == Decimal("0.04")
    # Doubling the output limit doubles that part, whatever the answer turns out to be.
    assert budget.worst_case_cost(PRICES, 0, 8_000) == Decimal("0.08")


def test_the_prompt_ceiling_is_the_byte_count_which_no_tokeniser_can_exceed() -> None:
    assert budget.prompt_token_ceiling("") == budget.REQUEST_OVERHEAD_TOKENS
    assert budget.prompt_token_ceiling("abcd", "ef") == 6 + budget.REQUEST_OVERHEAD_TOKENS
    # Two bytes for an accented letter, four for an emoji.
    assert (
        budget.prompt_token_ceiling(chr(0xE9) + chr(0x1F600)) == 6 + budget.REQUEST_OVERHEAD_TOKENS
    )


def test_a_calls_worst_case_is_recorded_from_the_prompt_and_the_output_limit(
    engine: Engine, run: ledger.RunStart
) -> None:
    call(engine, run, FakeSdk(message()))
    (row,) = recorded(engine)
    schema_text = json.dumps(OUTPUT_SCHEMA, sort_keys=True, ensure_ascii=False)
    ceiling = budget.prompt_token_ceiling(SYSTEM, USER, schema_text)
    limit = SETTINGS.synthesis.max_output_tokens
    assert row["worst_case_usd"] == budget.worst_case_cost(
        SETTINGS.synthesis_prices, ceiling, limit
    )
    assert row["worst_case_usd"] > row["cost_usd"]
    assert row["max_output_tokens"] == limit


# --- the allowance ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("now", "spent_before", "expected"),
    [
        # The first of a 31-day month, nothing spent: a thirty-first of the limit.
        ("2026-12-01T00:00:00+00:00", "0", Decimal(15) / 31),
        # The 14th: eighteen days left, today included.
        ("2026-12-14T11:30:00+00:00", "0", Decimal(15) / 18),
        ("2026-12-14T11:30:00+00:00", "6", Decimal(9) / 18),
        # The last day gets all that is left.
        ("2026-12-31T23:59:59+00:00", "6", Decimal(9)),
        # February in a year that is not a leap year.
        ("2027-02-01T00:00:00+00:00", "1", Decimal(14) / 28),
        # Overspent already: nothing, not a negative allowance.
        ("2026-12-14T11:30:00+00:00", "20", Decimal(0)),
        # The day is the UTC day: 20:00 in New York on the 13th is the 14th.
        ("2026-12-13T20:00:00-05:00", "0", Decimal(15) / 18),
    ],
)
def test_the_days_allowance_is_what_is_left_shared_over_the_days_left(
    now: str, spent_before: str, expected: Decimal
) -> None:
    allowance = budget.daily_allowance(
        Decimal("15.00"), Decimal(spent_before), datetime.fromisoformat(now)
    )
    assert allowance == expected


def test_spend_is_worked_out_from_the_recorded_calls(engine: Engine, run: ledger.RunStart) -> None:
    spend(engine, at=datetime(2026, 11, 30, 23, 59, 59, tzinfo=UTC), amount="5.00")  # last month
    spend(engine, at=datetime(2026, 12, 1, 0, 0, 0, tzinfo=UTC), amount="1.00")
    spend(engine, at=datetime(2026, 12, 13, 23, 59, 59, tzinfo=UTC), amount="2.00")
    spend(engine, at=datetime(2026, 12, 14, 0, 0, 0, tzinfo=UTC), amount="0.25")
    spend(engine, at=datetime(2026, 12, 14, 9, 0, 0, tzinfo=UTC), amount="0.50")
    found = budget.current_spend(engine, Decimal("15.00"), NOW)
    assert found.month_to_date == Decimal("3.75")
    assert found.today == Decimal("0.75")
    # What was left when today began, over the eighteen days left.
    assert found.daily_allowance == Decimal(12) / 18
    assert found.left_this_month == Decimal("11.25")
    assert found.left_today == Decimal(12) / 18 - Decimal("0.75")


def test_a_new_month_starts_from_nothing(engine: Engine, run: ledger.RunStart) -> None:
    spend(engine, at=datetime(2026, 12, 31, 23, 0, tzinfo=UTC), amount="14.99")
    found = budget.current_spend(engine, Decimal("15.00"), datetime(2027, 1, 1, 0, 0, tzinfo=UTC))
    assert (found.month_to_date, found.today) == (Decimal(0), Decimal(0))
    assert found.daily_allowance == Decimal(15) / 31


def test_a_time_without_a_time_zone_is_refused(engine: Engine) -> None:
    with pytest.raises(ValueError, match="time zone"):
        budget.current_spend(engine, Decimal("15.00"), datetime(2026, 12, 14, 11, 30))


def test_a_call_is_refused_when_it_could_pass_either_limit() -> None:
    state = Spend(
        month_to_date=Decimal("14.00"),
        today=Decimal("0.10"),
        monthly_limit=Decimal("15.00"),
        daily_allowance=Decimal("0.50"),
    )
    assert state.refusal(Decimal("0.40")) is None  # exactly reaching the allowance is allowed
    assert state.refusal(Decimal("0.41")) == "daily_allowance"
    assert state.refusal(Decimal("1.01")) == "monthly_limit"
    full = Spend(Decimal("15.00"), Decimal(0), Decimal("15.00"), Decimal("5.00"))
    assert full.refusal(Decimal("0.01")) == "monthly_limit"


# --- a call that succeeds ---------------------------------------------------------------------


def test_a_successful_call_returns_the_output_and_is_recorded(
    engine: Engine, run: ledger.RunStart
) -> None:
    sdk = FakeSdk(message())
    result = call(engine, run, sdk)
    assert result.succeeded
    assert (result.status, result.output, result.reason) == (CallStatus.SUCCEEDED, ANSWER, None)
    assert result.cost == Decimal("0.0054")
    (row,) = recorded(engine)
    assert row["id"] == result.call_id
    assert {k: row[k] for k in ("run_id", "attempt", "purpose", "prompt_version")} == {
        "run_id": run.run_id,
        "attempt": 1,
        "purpose": "synthesis",
        "prompt_version": "synthesis.test.1",
    }
    assert {k: row[k] for k in ("provider", "model", "effort")} == {
        "provider": "anthropic",
        "model": SETTINGS.synthesis.model,
        "effort": SETTINGS.synthesis.effort.value,
    }
    assert (row["tokens_in"], row["tokens_out"], row["cost_usd"]) == (1200, 300, Decimal("0.0054"))
    assert (row["status"], row["error_class"], row["latency_ms"]) == ("succeeded", None, 0)
    assert row["prices_verified_on"] == SETTINGS.price_table.verified_on
    assert row["created_at"].tzinfo is not None
    assert len(row["request_hash"]) == 64


def test_the_request_is_one_plain_messages_call(engine: Engine, run: ledger.RunStart) -> None:
    sdk = FakeSdk(message())
    call(engine, run, sdk)
    (request,) = sdk.requests
    assert request == {
        "model": SETTINGS.synthesis.model,
        "max_tokens": SETTINGS.synthesis.max_output_tokens,
        "system": SYSTEM,
        "messages": [{"role": "user", "content": USER}],
        "output_config": {
            "effort": SETTINGS.synthesis.effort.value,
            "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA},
        },
    }


FORBIDDEN = (
    "tools",
    "tool_choice",
    "mcp_servers",
    "container",
    "betas",
    "extra_headers",
    "extra_body",
    "extra_query",
    "context_management",
    "fallbacks",
    "thinking",
    "temperature",
    "top_p",
    "top_k",
    "stop_sequences",
    "metadata",
    "service_tier",
    "stream",
    "cache_control",
    "speed",
)


def test_the_request_carries_no_tools_and_no_file_batch_or_code_execution_feature(
    engine: Engine, run: ledger.RunStart
) -> None:
    sdk = FakeSdk(message())
    call(engine, run, sdk)  # FakeSdk fails the test if anything but messages.create is used
    (request,) = sdk.requests
    for name in FORBIDDEN:
        assert name not in request, name
    # The content is plain text: no document, file, image or tool block.
    assert isinstance(request["system"], str)
    assert all(isinstance(m["content"], str) for m in request["messages"])
    assert [m["role"] for m in request["messages"]] == ["user"]
    # And the module has no way to ask for more.
    source = (ROOT / "src" / "ultra_instinct" / "model" / "client.py").read_text(encoding="utf-8")
    code = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith("#"))
    code = code.split('"""', 2)[2]  # past the module's own description
    for word in (".beta", ".files", ".batches", "tool", "code_execution", "mcp", "container"):
        assert word not in code, word
    assert code.count("messages.create(") == 1


def test_the_model_effort_and_output_limit_come_from_the_settings(
    engine: Engine, run: ledger.RunStart
) -> None:
    changed = SETTINGS.model_copy(
        update={"synthesis": SETTINGS.synthesis.model_copy(update={"max_output_tokens": 1234})}
    )
    sdk = FakeSdk(message())
    call(engine, run, sdk, settings=changed)
    assert sdk.requests[0]["max_tokens"] == 1234
    assert recorded(engine)[0]["max_output_tokens"] == 1234


def test_only_the_text_of_the_answer_is_read(engine: Engine, run: ledger.RunStart) -> None:
    answer = message()
    answer.content = [
        SimpleNamespace(type="thinking", thinking="not the answer"),
        SimpleNamespace(type="text", text='{"notes": '),
        SimpleNamespace(type="something_new", text="ignored"),
        SimpleNamespace(type="text", text='["a"]}'),
    ]
    assert call(engine, run, FakeSdk(answer)).output == {"notes": ["a"]}


# --- refused by the budget check --------------------------------------------------------------


def test_a_call_over_the_allowance_is_refused_and_recorded(
    engine: Engine, run: ledger.RunStart
) -> None:
    # A limit so small that one day's share cannot cover the worst case of one call.
    sdk = FakeSdk()
    result = call(engine, run, sdk, settings=with_limit("0.50"))
    assert (result.status, result.reason, result.output) == (
        CallStatus.BUDGET_REFUSED,
        "daily_allowance",
        None,
    )
    assert result.cost == 0
    assert sdk.requests == []  # nothing was sent
    (row,) = recorded(engine)
    assert (row["status"], row["error_class"]) == ("budget_refused", "daily_allowance")
    assert (row["tokens_in"], row["tokens_out"], row["cost_usd"]) == (0, 0, 0)
    assert row["worst_case_usd"] > 0
    assert row["latency_ms"] is None
    assert len(row["request_hash"]) == 64


def test_a_call_over_the_monthly_limit_is_refused_and_recorded(
    engine: Engine, run: ledger.RunStart
) -> None:
    spend(engine, at=datetime(2026, 12, 2, tzinfo=UTC), amount="14.99")
    sdk = FakeSdk()
    result = call(engine, run, sdk)
    assert (result.status, result.reason) == (CallStatus.BUDGET_REFUSED, "monthly_limit")
    assert sdk.requests == []
    assert [row["status"] for row in recorded(engine)] == ["succeeded", "budget_refused"]


def test_the_check_assumes_the_whole_output_limit_is_used(
    engine: Engine, run: ledger.RunStart
) -> None:
    # $0.04 may be spent today. The answer would cost well under a cent, but the limit
    # allows 4,000 output tokens, which alone could cost $0.04, and the prompt adds more.
    limit = Decimal("0.04") * 18
    sdk = FakeSdk(message(output_tokens=1))
    result = call(engine, run, sdk, settings=with_limit(str(limit)))
    assert result.status is CallStatus.BUDGET_REFUSED
    assert sdk.requests == []
    # With a lower output limit the same call fits.
    smaller = with_limit(str(limit)).model_copy(
        update={"synthesis": SETTINGS.synthesis.model_copy(update={"max_output_tokens": 500})}
    )
    assert call(engine, run, sdk, settings=smaller).succeeded


def test_spend_today_counts_against_the_next_call(engine: Engine, run: ledger.RunStart) -> None:
    # Room for one call today, not two: the second is refused, whatever the first cost.
    worst = recorded_worst_case(engine, run)
    settings = with_limit(str(worst * 18 + Decimal("0.0001")))
    sdk = FakeSdk(message(), message())
    first = call(engine, run, sdk, settings=settings)
    second = call(engine, run, sdk, settings=settings)
    assert (first.status, second.status) == (CallStatus.SUCCEEDED, CallStatus.BUDGET_REFUSED)
    assert second.reason == "daily_allowance"
    assert len(sdk.requests) == 1


def recorded_worst_case(engine: Engine, run: ledger.RunStart) -> Decimal:
    schema_text = json.dumps(OUTPUT_SCHEMA, sort_keys=True, ensure_ascii=False)
    return budget.worst_case_cost(
        SETTINGS.synthesis_prices,
        budget.prompt_token_ceiling(SYSTEM, USER, schema_text),
        SETTINGS.synthesis.max_output_tokens,
    )


def test_a_loop_of_calls_is_stopped_by_the_allowance(engine: Engine, run: ledger.RunStart) -> None:
    # The fault the budget exists for: something calls again and again in one day.
    sdk = FakeSdk(*[message(input_tokens=5_000, output_tokens=4_000) for _ in range(40)])
    clock = Clock()
    results = [call(engine, run, sdk, clock=clock) for _ in range(40)]
    made = [r for r in results if r.status is CallStatus.SUCCEEDED]
    assert 0 < len(made) < 40
    assert all(r.status is CallStatus.BUDGET_REFUSED for r in results[len(made) :])
    assert len(sdk.requests) == len(made)
    # The day's spend stayed within the day's allowance, and every call is on record.
    assert sum(r.cost for r in made) <= Decimal("15.00") / 18
    assert len(recorded(engine)) == 40


# --- failed and declined calls ----------------------------------------------------------------

REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def status_error(kind: type[anthropic.APIStatusError], code: int) -> anthropic.APIStatusError:
    return kind("simulated", response=httpx2.Response(code, request=REQUEST), body=None)


@pytest.mark.parametrize(
    "error",
    [
        anthropic.APIConnectionError(request=REQUEST),
        anthropic.APITimeoutError(request=REQUEST),
        status_error(anthropic.RateLimitError, 429),
        status_error(anthropic.AuthenticationError, 401),
        status_error(anthropic.BadRequestError, 400),
        status_error(anthropic.InternalServerError, 500),
        anthropic.AnthropicError("simulated"),
    ],
    ids=lambda error: type(error).__name__,
)
def test_a_failed_call_is_recorded_with_its_cost_as_known(
    engine: Engine, run: ledger.RunStart, error: anthropic.AnthropicError
) -> None:
    sdk = FakeSdk(error)
    result = call(engine, run, sdk)  # does not raise
    assert (result.status, result.output) == (CallStatus.FAILED, None)
    assert result.reason == type(error).__name__
    # Nothing came back, so no cost is known.
    assert result.cost == 0
    (row,) = recorded(engine)
    assert (row["status"], row["error_class"]) == ("failed", type(error).__name__)
    assert (row["tokens_in"], row["tokens_out"], row["cost_usd"]) == (0, 0, 0)
    assert row["latency_ms"] == 0
    assert len(sdk.requests) == 1  # asked once, not again


def test_a_cut_off_answer_is_a_failure_recorded_with_what_it_cost(
    engine: Engine, run: ledger.RunStart
) -> None:
    cut = message('{"notes": ["A synth', stop_reason="max_tokens", output_tokens=4000)
    result = call(engine, run, FakeSdk(cut))
    assert (result.status, result.reason, result.output) == (
        CallStatus.FAILED,
        OUTPUT_TRUNCATED,
        None,
    )
    # 1200 in at $2 and 4000 out at $10, per million.
    assert result.cost == Decimal("0.0424")
    (row,) = recorded(engine)
    assert (row["tokens_in"], row["tokens_out"], row["cost_usd"]) == (1200, 4000, Decimal("0.0424"))


@pytest.mark.parametrize(
    "text",
    [
        "",
        "not json",
        '{"notes": ["cut off"',
        "[]",
        "null",
        '{"notes": "one string"}',
        '{"notes": [], "links": ["https://example.org/"]}',
        '{"other": []}',
        'Here you go: {"notes": []}',
    ],
)
def test_an_answer_that_is_not_in_the_schemas_shape_is_a_failure_with_its_cost(
    engine: Engine, run: ledger.RunStart, text: str
) -> None:
    result = call(engine, run, FakeSdk(message(text)))
    assert (result.status, result.reason, result.output) == (
        CallStatus.FAILED,
        INVALID_OUTPUT,
        None,
    )
    assert result.cost == Decimal("0.0054")
    assert recorded(engine)[0]["cost_usd"] == Decimal("0.0054")


def test_a_call_the_model_declines_is_recorded_with_what_it_cost(
    engine: Engine, run: ledger.RunStart
) -> None:
    declined = message("", stop_reason="refusal", output_tokens=20)
    result = call(engine, run, FakeSdk(declined))
    assert (result.status, result.reason, result.output) == (CallStatus.REFUSED, "refusal", None)
    assert result.cost == Decimal("0.0026")
    assert recorded(engine)[0]["status"] == "refused"


def test_a_failed_calls_cost_counts_against_the_budget(
    engine: Engine, run: ledger.RunStart
) -> None:
    cut = message("{", stop_reason="max_tokens", input_tokens=50_000, output_tokens=4000)
    call(engine, run, FakeSdk(cut))
    found = budget.current_spend(engine, Decimal("15.00"), NOW + timedelta(minutes=1))
    assert found.today == found.month_to_date == Decimal("0.14")


def test_an_error_that_is_not_the_providers_is_not_swallowed(
    engine: Engine, run: ledger.RunStart
) -> None:
    with pytest.raises(ZeroDivisionError):
        call(engine, run, FakeSdk(ZeroDivisionError()))


# --- what the record holds --------------------------------------------------------------------


def everything_stored(engine: Engine) -> str:
    with database.reading(engine) as connection:
        tables = [
            connection.execute(select(table)).all() for table in schema.metadata.sorted_tables
        ]
    return repr(tables)


def test_the_record_holds_no_prompt_and_no_answer(engine: Engine, run: ledger.RunStart) -> None:
    for sdk in (
        FakeSdk(message()),
        FakeSdk(message("Marker-In-The-Answer-77c0 but not JSON")),
        FakeSdk(message(stop_reason="max_tokens")),
        FakeSdk(anthropic.AnthropicError("Marker-In-The-Prompt-51aa echoed by the provider")),
    ):
        result = call(engine, run, sdk)
        assert "Marker" not in str(result.reason)
    stored = everything_stored(engine)
    assert "Marker-In-The-Prompt" not in stored
    assert "Marker-In-The-Answer" not in stored
    assert SYSTEM not in stored
    assert len(recorded(engine)) == 4


def test_the_request_hash_tells_requests_apart_without_their_text(
    engine: Engine, run: ledger.RunStart
) -> None:
    call(engine, run, FakeSdk(message()))
    call(engine, run, FakeSdk(message()))
    call(engine, run, FakeSdk(message()), user=USER + " ")
    same, again, different = (row["request_hash"] for row in recorded(engine))
    assert same == again
    assert same != different


def test_every_call_belongs_to_a_run(engine: Engine, run: ledger.RunStart) -> None:
    from sqlalchemy.exc import IntegrityError

    client = ModelClient(engine=engine, settings=SETTINGS, sdk=FakeSdk(message()), clock=Clock())
    with pytest.raises(IntegrityError):
        client.call(
            run_id=run.run_id + 99,
            attempt=1,
            purpose=CallPurpose.SYNTHESIS,
            prompt_version="synthesis.test.1",
            system=SYSTEM,
            user=USER,
            output_schema=OUTPUT_SCHEMA,
        )


# --- the SDK client ---------------------------------------------------------------------------


def test_the_sdk_client_takes_its_key_from_the_named_variable_and_does_not_retry() -> None:
    name = SETTINGS.provider.api_key_env
    client = sdk_client(SETTINGS, {name: "not-a-real-key"})
    assert isinstance(client, anthropic.Anthropic)
    assert client.max_retries == 0
    assert client.api_key == "not-a-real-key"


@pytest.mark.parametrize("environ", [{}, {"ANTHROPIC_API_KEY": ""}, {"SOME_OTHER_KEY": "value-x"}])
def test_a_missing_key_is_reported_without_any_value(environ: dict[str, str]) -> None:
    with pytest.raises(ModelClientError) as caught:
        sdk_client(SETTINGS, environ)
    assert SETTINGS.provider.api_key_env in str(caught.value)
    assert "value-x" not in str(caught.value)


def test_no_test_here_needs_a_key(
    monkeypatch: pytest.MonkeyPatch, engine: Engine, run: ledger.RunStart
) -> None:
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    assert call(engine, run, FakeSdk(message())).succeeded
