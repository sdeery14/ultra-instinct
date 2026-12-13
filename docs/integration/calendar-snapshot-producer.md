# Writing the calendar snapshot from Home Assistant

This guide is for whoever changes the Home System so that Home Assistant writes a calendar snapshot for Ultra Instinct each morning. That work happens in the Home System repository. Nothing in this repository reads, changes or deploys that one.

The decision behind this guide is [ADR-004](../adr/004-calendar-access.md). Where this guide and the ADR differ, the ADR wins. Reading the finished briefing back is covered in [the consumer guide](integrated-briefing-consumer.md).

## Why a file

Home Assistant already has the calendar. Ultra Instinct holds no calendar credential and makes no request to Google or to Home Assistant; it reads one file that Home Assistant writes. This is the exchange already used for AI Briefing, in the other direction.

## What to write

One JSON file, `latest.json`, in a snapshot directory that Ultra Instinct mounts **read-only**:

```text
<snapshot directory>/
  latest.json      the current snapshot; the only file Ultra Instinct reads
```

The directory is yours to choose on the host. It holds nothing else that Ultra Instinct needs, and it is not Ultra Instinct's export directory.

The file follows the `calendar_snapshot.v1` contract: [`schemas/calendar_snapshot.v1.schema.json`](../../schemas/calendar_snapshot.v1.schema.json). The contract is closed: a field it does not name makes the file invalid.

| Field | What to write |
|---|---|
| `schema_version` | Exactly `calendar_snapshot.v1` |
| `generated_at` | When the file was written, as a UTC instant ending in `Z`, for example `2026-12-14T11:00:00Z` |
| `timezone` | The IANA name of the time zone the household lives in, for example `America/New_York` |
| `window_start` | The first local date the snapshot covers: today, as `YYYY-MM-DD` |
| `window_end` | The last local date it covers: at least two days after `window_start` |
| `events` | Every event that overlaps the window, in start order. At most 200 events |

Each event:

| Field | What to write |
|---|---|
| `event_id` | A short identifier, unique within the file: letters, digits, `.`, `_` and `-`, at most 64 characters. A counter such as `e1`, `e2` is enough. Do not use the calendar's own event identifier if it contains an address |
| `title` | The event's title, at most 300 characters. Cut a longer title; do not skip the event |
| `all_day` | `true` or `false` |
| `start` | For a timed event, a UTC instant ending in `Z`. For an all-day event, a date `YYYY-MM-DD` |
| `end` | For a timed event, a UTC instant ending in `Z`. For an all-day event, the date of the day **after** its last day, which is how calendars already state it |
| `calendar_label` | A short label you choose for the calendar the event is on, for example `Personal` or `Family`, at most 64 characters. Not an account name and not an address |

## What not to write

- **No descriptions, attendees, locations, links or organiser.** The contract has no field for them, and they are on the deferred list. Anyone can send an invitation, so these fields are where hostile text would arrive.
- **No account name, email address or calendar address**, in any field.
- **Nothing from a calendar the owner has not chosen to include.** Which calendars are included is decided in the Home System, by the owner.

A title is still untrusted text. Write it as it is; Ultra Instinct screens it and escapes it. Do not try to clean it.

## Rules for writing

1. **Write atomically.** Write to a temporary file in the same directory, then rename it over `latest.json`. A reader must see the old file or the new one, never half of one.
2. **Write the whole file each time.** Do not append and do not keep events from an earlier day.
3. **Write before the run.** The order each morning is: snapshot, then Ultra Instinct's run, then the email. The times are set at deployment.
4. **Use UTC for timed events and the stated time zone for dates.** An all-day event has no time zone; a timed event is converted to UTC.
5. **An empty day is a valid file.** Write the file with `events` empty. Do not skip writing it: a missing or old file means "calendar unavailable", which is a different thing from "nothing on the calendar".
6. **If the calendar cannot be read, do not write.** Leave the previous file in place. It will be stale, and the briefing will say the calendar was unavailable.
7. **Never let this delay or break anything else.** Writing the snapshot is a side task of the morning automation.

## What Ultra Instinct does with it

It uses the snapshot only if the file exists, is valid against the schema with the `date` and `date-time` formats asserted, and its `generated_at` falls on today's date in the file's own `timezone`. Otherwise the calendar section of the briefing says the calendar was not available and the briefing is marked degraded. Nothing is retried and nothing fails.

It takes events for today and the next two days, reads `title`, the times, `all_day` and `calendar_label`, and nothing else. It never writes to the directory.

## Fixtures to test against

All of these are synthetic and written for this project. They may be copied into the Home System repository.

| File | What it is |
|---|---|
| [`tests/contracts/calendar_snapshot_v1/manifest.json`](../../tests/contracts/calendar_snapshot_v1/manifest.json) | Lists every example document, valid and invalid, and what each shows |
| `tests/contracts/calendar_snapshot_v1/valid/` | 4 valid snapshots: typical, no events, at the limits, and titles containing markup |
| `tests/contracts/calendar_snapshot_v1/invalid/` | 20 documents that each break one rule of the contract |

A writer's tests should check that what it produces validates against the schema, with the two date formats asserted as real calendar values. A JSON Schema validator treats `format` as a comment unless told to assert it. In Python, use a Draft 2020-12 validator from the `jsonschema` package; [`src/ultra_instinct/contracts.py`](../../src/ultra_instinct/contracts.py) shows the two format checks in a few lines.

Copy the schema into the Home System repository and load it from there. Do not fetch it at run time.

## Acceptance checks

The change in the Home System is done when all of these hold:

1. Each morning, before Ultra Instinct's run, `latest.json` is replaced with a file that is valid against the schema.
2. Its `generated_at` is that morning, and `window_start` is that day's local date.
3. An all-day event is written with dates, and its `end` is the day after its last day.
4. A timed event is written in UTC, and its local time is right on both sides of a daylight-saving change.
5. A day with no events produces a valid file with `events` empty.
6. With the calendar unreachable, no file is written and the rest of the morning automation runs as usual.
7. No description, attendee, location, account name or address appears anywhere in the file.
8. Ultra Instinct's container mounts the directory read-only.

## Not final until first use

Nothing writes this contract yet. Until the Home System starts writing it, the contract may still be corrected in place; after that, a change a writer could notice needs a new version. If something here does not fit what Home Assistant can produce, say so before building around it.
