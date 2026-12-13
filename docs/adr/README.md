# Architecture decision records

Decisions that bind [RFC v0.2](../rfc/Ultra-Instinct-RFC-v0.2.md). An ADR is proposed in a pull request and becomes accepted when the owner merges it. Records 001 to 006 were accepted on 2026-12-11. An accepted ADR is not edited to change its decision; a new ADR supersedes it.

| # | Title | Status | Decision in one line |
|---|---|---|---|
| [001](001-runtime-and-storage.md) | Runtime and storage | Accepted | One Python package run as a one-shot container from a host timer; SQLite; one run per cadence and local date |
| [002](002-security-boundary.md) | Security boundary and the AI Briefing exception | Accepted | Deterministic controls in code and owner-only files; a narrow exception lets screened AI Briefing fields into a tool-less synthesis call |
| [003](003-delivery-contract.md) | Delivery contract | Accepted | A versioned briefing file read by Home Assistant, which renders and sends; no email credential here |
| [004](004-calendar-access.md) | Calendar access | Accepted | Home Assistant writes a minimal calendar snapshot file; Ultra Instinct holds no calendar credential |
| [005](005-provider-model-and-budget.md) | Provider, model and budget | Accepted | Anthropic API with plain Messages calls; a Sonnet-class model; $15 a month enforced in code |
| [006](006-development-workflow-and-merge-authority.md) | Development workflow and merge authority | Accepted | AI Briefing's `/round`; the round merges eligible pull requests; five narrow owner-only categories |

Still to be written, at the point the RFC names:

| When | ADR |
|---|---|
| M2, before the evaluation set is scored | Screening selection criteria (RFC section 7.4) |
| M2, after the evaluation | Screening model and threshold, or the no-go outcome |
| M4 | The first item moved off the deferred list |
