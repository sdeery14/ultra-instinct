# Consuming the integrated briefing from Home Assistant

This guide is for whoever changes the Home Assistant integration that sends the morning email, so that the email also carries Ultra Instinct's integrated briefing. That work happens in the Home System repository. Nothing in this repository reads, changes or deploys that one.

The decision behind this guide is [ADR-003](../adr/003-delivery-contract.md). Where this guide and the ADR differ, the ADR wins. The other half of the Home System work, writing the calendar snapshot, is in [the snapshot guide](calendar-snapshot-producer.md).

This guide follows AI Briefing's consumer guide closely, on purpose: the decision rule and its reasons are the same, so one consumer can be written for both.

## What you get

Ultra Instinct writes one JSON file a day into an export directory:

```text
<export directory>/
  latest.json                  the current briefing; the only file a consumer reads
  archive/<briefing id>.json   every version ever exported, for audit
```

- `latest.json` follows the `integrated_briefing.v1` contract: [`schemas/integrated_briefing.v1.schema.json`](../../schemas/integrated_briefing.v1.schema.json).
- It is replaced by an atomic rename, so a reader sees the old file or the new one, never half of either.
- It is written by the morning run, before the email is sent. The times are set at deployment.
- Ultra Instinct never sends email, never calls Home Assistant and knows nothing about recipients.

Home Assistant mounts the export directory **read-only**. The host path is whatever the Ultra Instinct deployment uses for its export directory; the path inside the container is yours to choose.

The file holds three sections in a fixed order (calendar, AI Briefing, purchases), notes that connect items across them, and notices for anything screening held back. AI Briefing's stories are in it field for field, so a consumer of this file does not also need AI Briefing's.

## Which stage you are building

ADR-003 stages the move to one email, and each move is the owner's decision:

| Stage | Email |
|---|---|
| Development | The existing email, unchanged. Ultra Instinct's file is written but not consumed |
| Alongside (M1) | The existing email, plus the integrated briefing as a separate section or a second email |
| Consolidated (M3) | One email built from Ultra Instinct's file, keeping the existing personal content the owner wants |

This guide is enough to build the "alongside" stage. In that stage the existing email, including its own AI Briefing section, is left exactly as it is.

## The rule in one paragraph

Read `latest.json`. Show the briefing only if the file exists, is no larger than 1 MB, is valid JSON, is valid against the schema, is dated today in the time zone the file itself states, and its `status` is not `empty`. In every other case, and on any error at all, leave the briefing out, send the email exactly as it is sent today, and log the reason.

**The existing email must never fail, be delayed or change because of the briefing.** That is the one property to protect above all others.

## Step 1: decide whether to show it

Apply these checks in order. Stop at the first that fails.

| # | Check | If it fails, the reason is |
|---|---|---|
| 1 | The file exists and can be read | `missing` |
| 2 | It is at most 1 MB (read no more than that plus one byte) | `too_large` |
| 3 | It is UTF-8 and parses as JSON | `not_json` |
| 4 | It is valid against the schema, with the `date` and `date-time` formats asserted | `invalid` |
| 5 | Its `timezone` is a real IANA time zone | `invalid` |
| 6 | Its `local_date` is not before today, where "today" is the current date in the file's own `timezone` | `stale` |
| 7 | Its `local_date` is not after today | `future` |
| 8 | Its `status` is not `empty` | `empty` |

If every check passes the reason is `accepted` and the briefing is shown.

Notes on the checks:

- **Check 4, formats.** A JSON Schema validator treats `format` as a comment unless told to assert it, and a pattern cannot tell that 31 February is not a date. Assert `date` and `date-time` as real calendar values. The reference consumer shows how.
- **Check 4, validator.** Use a Draft 2020-12 validator. In Python that is the `jsonschema` package.
- **Check 6, the time zone.** Use the file's `timezone`, not the server's and not UTC. Late in the evening the UTC date is already tomorrow's.
- **`empty` is normal.** It means no source had anything to report. It is not an error and needs no warning.
- **`stale` at sending time is the signal that the morning run did not finish.** Log it at warning level. Before the run it is the ordinary state.
- **`degraded` is shown.** It is a real briefing in which a source was unavailable or something was held back; `degraded_reasons` says what, and the reader is told.
- **Log the reason, never the content.** The file holds text from web pages and calendar invitations. An error message from a validator can quote it.
- **Copy the schema into the Home System repository** and load it from there. Do not fetch it at run time.

## Step 2: render it

Render from the structured fields, with the integration's own HTML escaping. The reference consumer uses this order; the order of the three source sections is fixed by the contract, and the order of items within any list is the file's.

1. A heading for the briefing.
2. Each entry of `degraded_reasons`, as a short note. Present only when `status` is `degraded`.
3. Each of `quarantine_notices`: its `label`, as a short note. See "Held-back items" below.
4. `synthesis_notes`, if not empty: each note's `kind` (`observation`, `inference` or `recommendation`) and `text`, under a line that says a model wrote them. See "Synthesis notes" below.
5. **Calendar** (`sections.calendar`): each of `events` with its time, `title` and `calendar_label`.
   - A timed event's `start` and `end` are UTC instants. Show them in the file's `timezone`.
   - An all-day event's `start` and `end` are dates, and `end` is the day after its last day.
   - An event can last more than a day. Show the day it ends whenever that differs from the day it starts: the last day of an all-day event, and the end date of a timed event that crosses local midnight.
6. **AI Briefing** (`sections.ai_briefing`), rendered as AI Briefing's own guide says:
   - each of the section's own `degraded_reasons`, as a short note;
   - each of `stories`, in the order given: `headline`; `class`, `confidence` and `independent_source_count`; `summary`; `why_it_matters`; each of `evidence` as a link, `title` linking to `url`, followed by `source_name` and `source_role`;
   - `watchlist`, if not empty: each `headline` linking to its `url`, under a heading that says these are not yet well supported;
   - `concept_note`, if present: `title` and `body`, marked as background written by a model.
7. **Purchases** (`sections.purchases`): each of `items` with its `name`, `quantity_to_buy`, `line_total` if present and `planned_month` if present; then `total_to_buy` if present, shown as "at least" that amount when `total_is_lower_bound` is true.

**An unavailable section.** Each section has a `source_status`. When it is `unavailable`, its lists are empty and it carries an `unavailable_reason` written for the reader. Show the section's heading and that reason. Do not hide the section: a missing calendar must not look like an empty day.

**Amounts.** A money value is `minor`, an integer in the currency's minor units, and `currency`, a three-letter code. Show it as given. Do not add, convert or compare amounts: ProjectBudget is the authority for them. The reference consumer assumes two decimal places, which is right for the dollar; format per currency if another one appears.

Rules that are not optional:

- **Escape every string.** Titles, headlines, summaries, names, labels, reasons and notes all derive from untrusted web content, calendar invitations or model output. They may contain markup or text addressed to a model. They are displayed as text and nothing else. The fixture `valid/ready_text_with_markup.json` exists to test this.
- **Links: only from the file's address fields, `http` and `https` only.** The only addresses in the file are `url` in a story's `evidence` and in a `watchlist` entry. The schema already guarantees the scheme. Check again before writing an `href`, escape the address as an attribute value, and write the label without a link if the check fails.
- **Text that looks like an address stays text.** Do not turn addresses found inside a title, a note or any other text into links. Check that the mail template does not do it either.
- **Load nothing remote.** No images, style sheets, fonts or tracking of any kind are taken from the file, and nothing in it names one.
- **Never put any of the file into the integration's model prompt.** The integration's own model call has personal context. The file's text comes from the open web and from invitations anyone can send, and can carry instructions. The personal note is written exactly as it is today, from the inputs it has today. Do not ask the model to summarise, mention, introduce or "tie in" the briefing.
- **Do not reword, shorten or reorder.** Carry `confidence` and each note's `kind` through as given. A hedged item must not become a confident one on the way to the email.
- **An evidence link shows where a statement came from.** It does not show that the statement is true. Do not label links as "verified".
- Identifiers (`briefing_id`, `item_id`, `note_id`, `story_id`, `decision_id`) are not shown to the reader. Keep them available: the feedback page will need `briefing_id` and `item_id`.

The schema sets maximum lengths and counts for everything, so a valid file has a bounded size: at most 200 events, 5 stories, 10 watch items, 50 purchase items, 10 synthesis notes and one concept note. The largest valid example is a small fraction of 1 MB.

### Synthesis notes

A note is a model's statement connecting items from different sections. It is not a source.

- Say plainly that a model wrote the notes. Every note has `written_by` set to `model`.
- Show the `kind`. An inference or a recommendation must not read as a fact.
- `cites` lists the `item_id` of each item the note rests on, and every one is an item in the same file. The reference consumer shows what each cited item is called ("Based on: ...") so the reader can check the note against it. Showing that is recommended; showing the identifiers themselves is not.
- A note contains no link, and nothing in it is made into one.
- In M1 synthesis does not run on real data, so `synthesis_notes` is empty. Render nothing for it.

### Held-back items

When screening holds an item back, the item's text and links are nowhere in the file. A `quarantine_notices` entry stands in for it, with the `source` it came from and a short `label` that Ultra Instinct wrote. Show the label. There is nothing else to show, and a consumer must not try to find the item elsewhere, for example in AI Briefing's own export. The owner inspects a held-back item separately, on the host.

## Where the section goes

In the "alongside" stage the default is a separate, clearly headed section **after** the existing content, with everything before it unchanged. A second email from the same integration is the alternative; it keeps each email short and doubles the send and its failure modes. The choice is the owner's, made in the Home System repository.

Whichever is chosen, Home Assistant still owns recipients, sending and delivery idempotency.

## What a consumer must not do

- Read Ultra Instinct's SQLite database, or anything outside the export directory.
- Write to the export directory, or mount it read-write.
- Call Ultra Instinct, start its jobs or wait for them.
- Read from `archive/`. It is for audit.
- Retry, poll or delay the email waiting for a fresher file. Send at the usual time with whatever passes the rule.
- Cache a briefing across days. Yesterday's file is `stale` and is left out.

## A reference to copy from

[`tests/contracts/reference_consumer.py`](../../tests/contracts/reference_consumer.py) is a small standalone consumer: a `decide` function for step 1 and a `render_html` function for step 2. It imports only the Python standard library and `jsonschema`, so it can be read and adapted where this package is not installed. It is an illustration, not a library: copy what is useful and fit it to the integration's own style, template and escaping.

This repository's tests hold it to the contract: on every published case it must give the expected outcome, its output must contain no markup that came from the briefing, every link must be a plain web address taken from the file's address fields, and no identifier is shown.

Two things it leaves to you: it is synchronous, so in Home Assistant read the file off the event loop; and it formats every amount with two decimal places.

## Fixtures to test against

All of these are synthetic and written for this project. They may be copied into the Home System repository.

| File | What it is |
|---|---|
| [`tests/contracts/integrated_briefing_v1/manifest.json`](../../tests/contracts/integrated_briefing_v1/manifest.json) | Lists every example document, valid and invalid, and what each shows |
| `tests/contracts/integrated_briefing_v1/valid/` | 7 valid briefings: typical, no synthesis notes, at the limits, a source unavailable, an item held back, empty, and text containing markup |
| `tests/contracts/integrated_briefing_v1/invalid/` | 36 documents that each break one rule of the contract |
| [`tests/contracts/integrated_briefing_v1_consumer/cases.json`](../../tests/contracts/integrated_briefing_v1_consumer/cases.json) | For a file and a moment, the expected outcome (`render` or `omit`) and reason. File names in it are relative to `tests/contracts/` |
| `tests/contracts/integrated_briefing_v1_consumer/truncated.json` | A file cut off part-way |
| `tests/contracts/integrated_briefing_v1_consumer/unknown_timezone.json` | A file that passes the schema but names a time zone that does not exist |

A consumer's tests should run every case in `cases.json`, and treat every `valid/` and `invalid/` file as a case at the `default_now` moment: a valid file is rendered unless its status is `empty`, and an invalid file is omitted as `invalid`. Every example is dated 2026-12-14 in `America/New_York`, so the consumer's clock must be something a test can set.

## Acceptance checks

The change in the Home System is done when all of these hold:

1. With a valid file for today, the email contains the full briefing with working source links, where the owner chose to put it.
2. With the file removed, the email is sent with its existing content only.
3. With the file corrupted (for example, truncated), the same.
4. With the file dated yesterday, the same.
5. With an `empty` briefing, the same, and nothing is logged as an error.
6. With `valid/ready_text_with_markup.json`, the markup appears in the email as visible text and nothing executes, loads or changes the layout.
7. With `valid/degraded_source_unavailable.json`, the unavailable section is shown with its reason and the other sections are complete.
8. With `valid/degraded_quarantine.json`, the notice is shown.
9. The prompt sent to the integration's model is byte-for-byte what it would have been without the briefing.
10. With the export directory unmounted or unreadable, the email is still sent on time.
11. The export directory is mounted read-only.

## Feedback

ADR-003 defers feedback to M3. It will reuse AI Briefing's pattern: a page served by Home Assistant behind its login, which writes one feedback file per action into a directory Ultra Instinct reads. The contract for that file is not written yet. The only thing to keep in mind now is that the page will need each item's `briefing_id` and `item_id`.

## Not final until first use

No consumer reads this contract yet, and the purchases section was designed before the ProjectBudget adapter exists. Until the Home System starts reading it, the contract may still be corrected in place; after that, a change a consumer could notice needs a new version.
