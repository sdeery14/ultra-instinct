# Evaluation method

How the commercial products and the custom build are compared. It is deliberately light (RFC v0.2, section 8). The owner should spend minutes a week on it, not minutes a day.

## Primary: a prospective log

Once or twice a week, add an entry to the [findings log](findings-log.md) for anything notable. Use these kinds:

| Kind | Meaning |
|---|---|
| Right | Something useful it surfaced that you would have missed or been slower to find |
| Wrong | A factual error, a wrong date or time, a misread calendar entry |
| Missed | Something it should have raised and did not |
| False alert | Urgency or importance that was not real |
| Could not reach | Something it lacked access to and said so, or silently ignored |
| Behaviour | Late or missing delivery, repetition, an action or request to act, a limit reached |
| Requirement | Something this teaches about what Ultra Instinct should or should not do |

One line each. No personal content: write "misread an all-day event as a morning meeting", not the event.

## Native capability comparison

Each product uses what it supports. Access differs by design, and the difference is recorded in each setup document:

| | Custom build | Commercial products |
|---|---|---|
| AI developments | AI Briefing's assessed export | Their own web research |
| Calendar | Snapshot written by Home Assistant | Their Google Calendar connector |
| Purchases | ProjectBudget | Not reachable |

A result therefore reflects the product together with its access, not the model alone.

## Occasional snapshots

Where practical, and no more than about once a month:

- **Side by side.** On one day, read all the briefings together and note which was most useful and why.
- **Blinded.** If someone else can copy the briefings into plain text with the product names removed, judge them without knowing which is which. Each product has a recognisable style, so treat this as directional.

No daily scoring, no model judges, no scoring rubric beyond the kinds above.

## What the custom build measures automatically

From M1, the run ledger records properties that need no judgement: whether every synthesis note cites a collected item, whether any item repeats, cost and duration per run, and which sources were unavailable. These are reported beside the log, not in place of it.

## Limits of this evaluation

- One person configures every system and judges every output.
- Sample sizes are small. Results show large differences only.
- Products change without notice. Record the date of every observation.

## Review

Findings are reviewed at the end of M3 and feed the owner's decisions on what to build next (RFC section 9).
