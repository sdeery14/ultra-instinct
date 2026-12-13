# ADR 004 — Calendar access

- Status: Accepted by the owner on 2026-12-11 (pull request #9, merged 2026-12-12 01:31 UTC)
- Date: 2026-12-11
- Implements: RFC v0.2 sections 5.2 and 11 (U1, U5); owner decisions D4 and D11
- Evidence: [follow-up research](../research/2026-12-11-screening-calendar-data-handling.md), section 2

## Context

The RFC left the calendar access path open, with a preference for Home Assistant's calendar interface if its Google integration was present, and a requirement that no credential be broader than the data it reads.

Checked on 2026-12-11:

- The owner's Home Assistant already has calendar entities, and its existing morning email already reads them.
- A Home Assistant long-lived token is not limited to calendars. It grants that user's whole API.
- Google's terms from February 2027 apply to tools "driven by" an AI agent or model and are silent on deterministic collection followed by a model call.

## Decision

1. **Home Assistant writes a calendar snapshot file; Ultra Instinct reads it.** Before each run, Home Assistant writes `calendar_snapshot.v1` into a directory that Ultra Instinct mounts read-only. This is the file exchange already used for AI Briefing, in the other direction.
2. **Ultra Instinct holds no calendar credential** and makes no request to Google or to Home Assistant.
3. **The snapshot is minimal at the source.** For each event in the window: title, start, end, all-day flag and a calendar label. Descriptions, attendees and locations are not written (they are on the deferred list).
4. **Freshness.** The snapshot states when it was generated and the window it covers. Ultra Instinct uses it only if it validates and was generated today in its own time zone; otherwise the calendar source is unavailable and the briefing is degraded.
5. **Event titles are untrusted text.** Anyone can send an invitation. Titles are preprocessed and screened like any other item.
6. **The contract** is a closed JSON Schema in `schemas/` with synthetic fixtures, written in M1.

## Why this path

| Option | Credential held by Ultra Instinct | Verdict |
|---|---|---|
| Snapshot file written by Home Assistant | None | **Chosen** |
| Home Assistant REST interface | A token for the whole Home Assistant API | Rejected: broader than the data, and a narrower option exists |
| Google Calendar API, personal OAuth client, `calendar.events.owned.readonly` | A refresh token limited to reading owned events | Not chosen for the owner; see below |
| Secret iCal address | An unscoped bearer URL for a whole calendar | Rejected |
| Workspace MCP server or CLI | OAuth, plus a new dependency aimed at agents | Rejected for V1 |

The snapshot path also settles the Google terms question for V1: Ultra Instinct calls no Google interface, so it is not a Google access tool at all.

## Consequences

- **A Home System change is needed**, made by the owner there: write the snapshot before the run. Until it exists, the calendar source reports unavailable and development uses fixtures.
- Ordering matters: snapshot, then the run, then the email. The times are set at deployment.
- **Other users of the open-source application** will not have this Home Assistant setup. A direct Google adapter with the narrow OAuth scope is the documented alternative for them. It is not built in V1 and is added to the deferred list by this ADR. Building it will need its own decision on Google's agent terms.
