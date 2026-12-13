# ADR 001 — Runtime and storage

- Status: Accepted by the owner on 2026-12-11 (pull request #9, merged 2026-12-12 01:31 UTC)
- Date: 2026-12-11
- Implements: RFC v0.2 sections 5.1, 5.5 and 5.6; owner decision D2

## Context

The RFC accepts a scheduled one-shot pipeline on the Raspberry Pi. AI Briefing already runs this way on the same class of host (its ADR-001, ADR-002 and ADR-008), and its code for the run ledger, budget and export is the closest reusable implementation.

## Decision

1. **One Python package**, `ultra_instinct`, Python 3.12, managed with `uv`. One command: `ultra-instinct run --cadence daily`, plus `doctor` for host checks. No server, no worker, no queue.
2. **One run is one process.** A host systemd timer (`Persistent=true`) starts a one-shot Compose service under `flock`. The container runs read-only, without capabilities, as a non-root user, with a memory limit. The limit is set from the host check (M0 issue 0.4) and the classifier measurement (M2); 512 MB is the starting assumption.
3. **Stages are plain functions called in order:** ledger, collect, preprocess, screen, synthesise, validate, export, close. A failed stage is recorded and later stages run with what is available, so one failed source yields a degraded briefing.
4. **SQLite is the system of record**, one file, WAL mode, one writer, with Alembic migrations. Tables for runs, stage results, model calls, screening decisions, delivered items and (from M3) feedback.
5. **Idempotency key: `(cadence, local date)`.** A second run for a completed key does nothing and spends nothing. The local date is computed in the configured time zone.
6. **Late and missed runs.** The timer fires after AI Briefing's morning export and before Home Assistant sends. A run that starts late still writes today's file; the consumer uses a file only when its local date is today (ADR-003), so a file that arrives after the email has gone is simply not used. Past days are never back-filled.
7. **Inputs and outputs are directories on the host**, mounted into the container: AI Briefing's export (read-only), the calendar snapshot (read-only, ADR-004), Ultra Instinct's data, and Ultra Instinct's export. ProjectBudget is reached over HTTP (see "Open").
8. **Port, do not redesign.** The run ledger, budget check, degraded-status model, atomic export, `doctor` and backup follow AI Briefing's implementations. The code is copied and adapted; AI Briefing is not a dependency.
9. **Observability is the ledger and JSON logs.** Each stage records model, tokens, cost, duration, status, prompt version and an input hash. No tracing backend in V1.

## Rejected

| Option | Why |
|---|---|
| Long-lived process or in-process scheduler | Nothing in V1 needs to react between runs |
| Workflow engine | A run takes minutes and can be re-run |
| PostgreSQL | One writer, one host, small data |
| AI Briefing as a library | It is unpublished and has no stable Python interface |

## Open

- **ProjectBudget is not reachable from the Pi today.** It listens on `127.0.0.1` on the machine that runs it. Until the owner decides where it runs (M0 issue 0.4), the purchase section reports the source as unavailable and the briefing is degraded. No change is made to ProjectBudget from this repository.
- **AI Briefing is not yet deployed on the Pi.** Until it is, development uses its published contract fixtures.
- **Host capacity** is unmeasured (M0 issue 0.4).
