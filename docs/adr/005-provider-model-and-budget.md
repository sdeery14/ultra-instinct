# ADR 005 — Provider, model and budget

- Status: Accepted by the owner on 2026-12-11 (pull request #9, merged 2026-12-12 01:31 UTC)
- Date: 2026-12-11
- Implements: RFC v0.2 sections 5.6 and 6.5; owner decision D6
- Evidence: [follow-up research](../research/2026-12-11-screening-calendar-data-handling.md), section 3

## Context

V1 makes a small number of tool-less model calls a day, on private data, within $15 a month. AI Briefing already uses the Anthropic API through the official SDK with schema-constrained output and enforces its budget in code (its ADR-009).

## Decision

1. **One provider: the Anthropic API**, through the official `anthropic` Python SDK, authenticated with an API key from the environment. No provider abstraction.
2. **Plain Messages calls with structured output only.** No tools, no Files API, no Message Batches, no hosted code execution, no Managed Agents. Each of those stores data longer than the default, and using one needs a new ADR.
3. **Model: a Sonnet-class model for synthesis**, named in `config/` as `claude-sonnet-5-5` at the time of writing. Effort is set explicitly; no sampling parameters are set. Changing the model is a change to `config/` and waits for the owner.
4. **Covered Models are excluded.** The Fable and Mythos families require at least 30 days' retention with safety review and are not eligible for zero retention by default. They are not used without a new ADR.
5. **Screening uses no hosted model.** It is a local classifier (RFC section 7), so it costs nothing against this budget.
6. **Budget: $15 a calendar month**, separate from AI Briefing's. Enforced in code, following AI Briefing's implementation:
   - a daily allowance of the remaining budget divided by the remaining days;
   - a worst-case cost check before every call, using recorded prices and the output limit;
   - every call recorded, including refused and failed ones;
   - when the allowance is spent, synthesis is skipped and the briefing is degraded with a stated reason.
7. **Prices are data.** They are recorded in `config/` with the date they were checked against Anthropic's pricing page. They are checked when the package first makes a call (M1) and whenever the model changes.
8. **Data handling assumptions** are those of RFC section 6.5: no training on API content; retention of up to 30 days; up to 2 years for content flagged by safety systems; longer where law requires. JSON schemas sent for structured output contain no private data. The application submits no feedback to the provider.

## Consequences

- One synthesis call a day leaves most of the budget unused. The cap is a ceiling against a fault, such as a retry loop, more than a constraint.
- If the Sonnet-class model proves weak at cross-domain reasoning, an Opus-class model is a configuration change within the same rules. If it proves more than is needed, so is a Haiku-class model.
- A second provider is on the deferred list.

## Rejected

| Option | Why |
|---|---|
| A provider-neutral interface from the start | No second provider is planned; AI Briefing made the same choice |
| Subscription sign-in instead of an API key | Not available to third-party applications; an open-source application must document API-key use |
| Batch calls for the discount | 29-day storage, and the saving is negligible at this volume |
