# Contract schemas

The file formats Ultra Instinct reads and writes. Each is a closed JSON Schema (draft 2020-12): no unknown fields, and a maximum on every string and list. A document is valid only when it passes the schema **and** its `date` and `date-time` values are real dates; `ultra_instinct.contracts.contract_validator` checks both.

This directory is part of the security boundary. A change here waits for the owner ([ADR-006](../docs/adr/006-development-workflow-and-merge-authority.md)).

| Schema | Written by | Read by | Decision |
|---|---|---|---|
| [`calendar_snapshot.v1`](calendar_snapshot.v1.schema.json) | Home Assistant | Ultra Instinct | [ADR-004](../docs/adr/004-calendar-access.md) |
| [`daily_briefing.v1`](daily_briefing.v1.schema.json) | AI Briefing | Ultra Instinct | [ADR-003](../docs/adr/003-delivery-contract.md), decision 5 |
| [`integrated_briefing.v1`](integrated_briefing.v1.schema.json) | Ultra Instinct | Home Assistant | [ADR-003](../docs/adr/003-delivery-contract.md) |

Example documents, valid and invalid, are under [`tests/contracts/`](../tests/contracts/), each set with a manifest that says what every file shows.

## `daily_briefing.v1` is a copy

AI Briefing owns that contract. The file here is an unchanged copy, so that Ultra Instinct validates what it reads without depending on AI Briefing's package. [`provenance.json`](provenance.json) records the repository, commit, path, Git blob identifier and SHA-256 it was copied from, and a test fails if the file differs. To take a newer version, copy the file again and update the record in the same pull request; do not edit the copy.

The schema and AI Briefing's example documents under `tests/contracts/daily_briefing_v1/` and `tests/contracts/daily_briefing_v1_consumer/` are from the AI Briefing repository, which is licensed under Apache-2.0. They are reproduced unchanged.

## What `integrated_briefing.v1` leaves to code

The schema cannot express these; the code that builds the briefing enforces them and its tests check them:

- every identifier a synthesis note cites is an item in the same briefing;
- a note's text contains nothing that resembles a link;
- an unavailable source makes the briefing `degraded`;
- a quarantined item's text and links appear nowhere in the file.

## Not final until first use

No consumer reads `calendar_snapshot.v1` or `integrated_briefing.v1` yet. The purchases section in particular was designed before the ProjectBudget adapter exists. Until the Home System starts using a contract, it may still be corrected in place; after that, a change that a consumer could notice needs a new version.
