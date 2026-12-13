"""The one path by which the application calls a model (ADR-005, ADR-002). Ported from AI
Briefing's model client and reduced to what one synthesis call a day needs.

Every call goes through :meth:`ModelClient.call`, which in order:

1. works out the most the call could cost, and refuses it if that would pass the monthly
   limit or the day's allowance;
2. sends one plain Messages request through the official SDK: a system text, a user text
   and a schema for the answer. No tools, no files, no batch, no code execution, no beta
   feature, no sampling parameter;
3. checks that the answer is JSON in the schema's shape before returning it;
4. records the call, whatever happened: answered, declined by the model, refused by the
   budget check, or failed.

The record is committed at once, on its own, so it survives whatever the run does next.
A refusal or a failure is returned as a result and not raised: one bad call must not fail
a run. Nothing here can call a model without the budget check or the record.

**The record holds no prompt and no answer.** A request is known by a hash; the rest is
names, counts, amounts and the class name of an error (ADR-002).

**One call is one request.** The SDK client this module builds does not retry by itself,
so a request the budget check did not see is never sent.

**The answer is still untrusted.** Being in the schema's shape does not make it safe to
show. The rules in ``ultra_instinct.validation`` decide that, and the caller applies them.
"""

import hashlib
import json
import os
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import anthropic
from jsonschema import Draft202012Validator
from sqlalchemy import Engine, insert

from ultra_instinct.model.budget import (
    MONTHLY,
    Usage,
    cost,
    current_spend,
    prompt_token_ceiling,
    worst_case_cost,
)
from ultra_instinct.settings import Settings
from ultra_instinct.storage import schema
from ultra_instinct.storage.schema import CallPurpose, CallStatus

# Why a call has no output, beyond a provider error's own class name.
OUTPUT_TRUNCATED = "output_truncated"
INVALID_OUTPUT = "invalid_output"

TIMEOUT_SECONDS = 120.0

Clock = Callable[[], datetime]


class ModelClientError(RuntimeError):
    """The client cannot be set up. The message never holds a credential."""


def utc_now() -> datetime:
    return datetime.now(UTC)


def sdk_client(settings: Settings, environ: Mapping[str, str] | None = None) -> anthropic.Anthropic:
    """The SDK client, with the API key from the environment variable ``config/`` names.

    It does not retry: a retry would be a request the budget check never saw.
    """
    key = (os.environ if environ is None else environ).get(settings.provider.api_key_env)
    if not key:
        raise ModelClientError(
            f"the API key is not set: {settings.provider.api_key_env} is empty or missing"
        )
    return anthropic.Anthropic(api_key=key, max_retries=0, timeout=TIMEOUT_SECONDS)


@dataclass(frozen=True)
class CallResult:
    """What came of a call. ``output`` is set only when the status is ``succeeded``."""

    status: CallStatus
    call_id: int
    cost: Decimal
    output: Any = None
    # Why there is no output: a short code or an error's class name. Never the answer.
    reason: str | None = None

    @property
    def succeeded(self) -> bool:
        return self.status is CallStatus.SUCCEEDED


def _text(message: Any) -> str:
    """The answer's text. Thinking blocks and anything else the model returns are not
    part of the answer."""
    return "".join(
        str(getattr(block, "text", ""))
        for block in message.content
        if getattr(block, "type", None) == "text"
    )


def _usage(message: Any) -> Usage:
    usage = message.usage
    return Usage(
        input_tokens=int(usage.input_tokens or 0),
        output_tokens=int(usage.output_tokens or 0),
        cache_read_input_tokens=int(getattr(usage, "cache_read_input_tokens", 0) or 0),
        cache_creation_input_tokens=int(getattr(usage, "cache_creation_input_tokens", 0) or 0),
    )


def _in_shape(text: str, output_schema: Mapping[str, Any]) -> tuple[bool, Any]:
    try:
        output = json.loads(text)
    except ValueError:
        return False, None
    if next(Draft202012Validator(dict(output_schema)).iter_errors(output), None) is not None:
        return False, None
    return True, output


class ModelClient:
    def __init__(
        self,
        *,
        engine: Engine,
        settings: Settings,
        sdk: Any,
        clock: Clock = utc_now,
        timer: Callable[[], float] = time.monotonic,
    ) -> None:
        """``sdk`` is an ``anthropic.Anthropic`` client, or in tests something that stands
        in for one. Only its ``messages.create`` is ever used."""
        self._engine = engine
        self._settings = settings
        self._sdk = sdk
        self._clock = clock
        self._timer = timer

    def call(
        self,
        *,
        run_id: int,
        attempt: int,
        purpose: CallPurpose,
        prompt_version: str,
        system: str,
        user: str,
        output_schema: Mapping[str, Any],
    ) -> CallResult:
        """Make one model call and return its output, or why there is none.

        Call this outside any database transaction: the record of the call is committed
        here, at once.
        """
        settings = self._settings
        synthesis, prices = settings.synthesis, settings.synthesis_prices
        schema_text = json.dumps(output_schema, sort_keys=True, ensure_ascii=False)
        # Exactly what is sent. Tests check that nothing else ever is.
        request: dict[str, Any] = {
            "model": synthesis.model,
            "max_tokens": synthesis.max_output_tokens,
            "system": system,
            "messages": [{"role": "user", "content": user}],
            "output_config": {
                "effort": synthesis.effort.value,
                "format": {"type": "json_schema", "schema": dict(output_schema)},
            },
        }
        request_hash = hashlib.sha256(
            json.dumps(request, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        worst = worst_case_cost(
            prices, prompt_token_ceiling(system, user, schema_text), synthesis.max_output_tokens
        )

        def record(
            status: CallStatus,
            *,
            usage: Usage | None = None,
            reason: str | None = None,
            latency_ms: int | None = None,
            output: Any = None,
        ) -> CallResult:
            used = usage or Usage()
            spent = cost(prices, used)
            with self._engine.begin() as connection:
                call_id = connection.execute(
                    insert(schema.model_calls)
                    .values(
                        run_id=run_id,
                        attempt=attempt,
                        purpose=purpose.value,
                        prompt_version=prompt_version,
                        provider=settings.provider.name,
                        model=synthesis.model,
                        effort=synthesis.effort.value,
                        max_output_tokens=synthesis.max_output_tokens,
                        request_hash=request_hash,
                        tokens_in=used.prompt_tokens,
                        tokens_out=used.output_tokens,
                        cost_usd=spent,
                        worst_case_usd=worst,
                        prices_verified_on=settings.price_table.verified_on,
                        latency_ms=latency_ms,
                        status=status.value,
                        error_class=reason,
                        created_at=self._clock(),
                    )
                    .returning(schema.model_calls.c.id)
                ).scalar_one()
            return CallResult(status, int(call_id), spent, output=output, reason=reason)

        # 1. The budget check, before anything is sent.
        spend = current_spend(self._engine, settings.budget.monthly_limit, self._clock())
        refusal = spend.refusal(worst)
        if refusal is not None:
            return record(CallStatus.BUDGET_REFUSED, reason=refusal)

        # 2. The call.
        started = self._timer()
        try:
            message = self._sdk.messages.create(**request)
        except anthropic.AnthropicError as error:
            # Only the kind of error is kept: the SDK's message can repeat the request.
            # Nothing came back, so no cost is known.
            latency = int((self._timer() - started) * 1000)
            return record(CallStatus.FAILED, reason=type(error).__name__, latency_ms=latency)
        latency = int((self._timer() - started) * 1000)
        usage = _usage(message)

        # 3. The answer, checked before anything can use it. Each outcome is recorded with
        #    what the provider says it cost.
        if message.stop_reason == "refusal":
            # The model declined. A normal outcome, and it is billed.
            return record(CallStatus.REFUSED, usage=usage, reason="refusal", latency_ms=latency)
        if message.stop_reason == "max_tokens":
            return record(
                CallStatus.FAILED, usage=usage, reason=OUTPUT_TRUNCATED, latency_ms=latency
            )
        in_shape, output = _in_shape(_text(message), output_schema)
        if not in_shape:
            return record(CallStatus.FAILED, usage=usage, reason=INVALID_OUTPUT, latency_ms=latency)
        return record(CallStatus.SUCCEEDED, usage=usage, latency_ms=latency, output=output)


__all__ = [
    "INVALID_OUTPUT",
    "MONTHLY",
    "OUTPUT_TRUNCATED",
    "CallResult",
    "ModelClient",
    "ModelClientError",
    "sdk_client",
]
