# ADR 003 — Delivery contract

- Status: Accepted by the owner on 2026-12-11 (pull request #9, merged 2026-12-12 01:31 UTC)
- Date: 2026-12-11
- Implements: RFC v0.2 section 5.4; owner decisions D1, D3 and D8

## Context

Delivery is by email through the existing Home Assistant infrastructure. Home Assistant already sends a morning email, already owns recipients and sending, and already consumes AI Briefing's export through a file exchange (AI Briefing ADR-006). The long-term aim is one integrated morning email; the existing email keeps running until then.

## Decision

1. **Ultra Instinct writes a file; Home Assistant sends the email.** Ultra Instinct never sends email, holds no email credential and never chooses a recipient.
2. **The file is `latest.json`** in Ultra Instinct's export directory, replaced by atomic rename, with a copy under `archive/` for audit. Home Assistant mounts the directory read-only.
3. **The contract is `integrated_briefing.v1`**, a closed JSON Schema in `schemas/`, written in M1. It carries:
   - identity and freshness: schema version, briefing identifier, local date, time zone, generation time;
   - status: `ready`, `degraded` or `empty`, with reasons written for the reader;
   - sections in a fixed order, one per source, each with its source status and its items;
   - synthesis notes, each typed as observation, inference or recommendation, each citing item identifiers, each marked as model-written;
   - quarantine notices;
   - links only as fields of collected items, `http` or `https`.
4. **Consumer rules** follow AI Briefing's guide: use the file only if it validates, its local date is today in the file's own time zone, and its status is not `empty`; escape every string; allow only `http` and `https` links; load no remote resource; do not reword, shorten or reorder; put none of it into a model prompt.
5. **AI Briefing's section is carried through unchanged.** Ultra Instinct copies the exported stories into its own file field for field, so the consumer needs one file.
6. **Consolidation is staged** (D8):

   | Stage | Email |
   |---|---|
   | Development | The existing email, unchanged. Ultra Instinct's file is written but not consumed |
   | Alongside (M1) | The existing email, plus the integrated briefing as a separate section or a second email |
   | Consolidated (M3) | One email built from Ultra Instinct's file, keeping the existing personal content the owner wants |

   Moving between stages is the owner's decision each time.
7. **Feedback** (M3) reuses AI Briefing's pattern: Home Assistant writes one `feedback_event` file per action into a directory Ultra Instinct reads.

## Consequences

- The Home Assistant changes (reading the file, rendering it, and later the feedback page) are made in the owner's Home System repository, not here. This repository supplies the schema, fixtures and a consumer guide, as AI Briefing does.
- A briefing that is not ready when Home Assistant sends is not delivered that day. The run records it; nothing retries.
- The email passes through Home Assistant's email service, which is accepted risk R7.

## Rejected

| Option | Why |
|---|---|
| Ultra Instinct sends email itself | A second sender, a credential on the Pi, and recipient choice outside Home Assistant |
| Ultra Instinct renders HTML for Home Assistant to insert | Moves the escaping boundary to the producer; AI Briefing rejected it for the same reason |
| Calling a Home Assistant notify service | Needs a Home Assistant token, which is not limited to that service |
