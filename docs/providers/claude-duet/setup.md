# Claude Duet — setup

How to configure Claude Duet for the daily briefing, what it may access, and what is known about its limits.

Product facts below were read from Anthropic's own pages on 2026-12-11 (sources in the [initial research](../../research/2026-12-11-initial-research.md), section 9). Menus change. Where the product differs from this document, the product is right: note the difference in the configuration log.

## What it is

A standalone always-on agent with a single ongoing thread, on iOS, Android, Mac and the web. Out of preview since 10 December 2026 on Pro and above. It delivers a morning brief and checks connected apps every few hours; it does not run continuously.

## Before you start

- A Claude plan that includes Duet.
- The personalised copy of the [briefing specification](../briefing-specification.md), kept privately.
- A decision on which Google account's calendar is connected.

## Setup

1. **Open Duet** and complete its first-run steps.
2. **Connect Google Calendar only.** Duet uses the account's existing connectors, memory and skills, so check what the account already has connected before starting. Disconnect everything outside the agreed scope (Google Calendar) first. Keeping any other connector is a scope expansion: it needs the owner's explicit approval, recorded in the configuration log with its date and reason, before the experiment starts. Noting that a connector was left on is not approval.
3. **Set approvals.** Do not create standing rules that allow sending, paying, signing or deleting. Leave those behind an approval card. Add no payment method.
4. **Review memory.** Duet uses the account's Claude memory and can search past chats. Decide whether to reset memory before starting.
5. **Give it the briefing.** Paste the personalised instructions and ask for them to run every day at the delivery time. Duet also has its own built-in morning brief; decide whether to replace it with the specification or run both, and record which.
6. **Check the first delivery** and record it in the [findings log](../findings-log.md).

## Permissions granted

| Access | Granted | Notes |
|---|---|---|
| Google Calendar | Read | The connector may allow more than read; record what the consent screen asks for |
| Web research | Yes | Built in |
| Email, files, other connectors | No | Disconnect any the account already has, unless approved as a scope expansion |
| Cloud browser sign-ins, payment | No | |
| Non-sensitive preferences | Yes | Only as written in the instructions |

## Known limits and behaviours

From Anthropic's documentation unless marked.

- **Checks are periodic.** Anthropic says Duet "may not catch urgent items right away".
- **Scheduled routines may act without asking**, checked by an automatic classifier; payment always asks. This is why step 3 matters.
- **Usage.** Background work counts toward the plan's weekly limit. At the limit the brief and check-ins pause.
- **Memory persists after disconnecting** an app. Memory can be reset.
- **Prompt injection.** Anthropic states Duet "may be affected by prompt injection" from connected content and web pages.
- **Feedback** is given in conversation: what you want to hear about and how often.
- **No documented export or interface** for retrieving briefings.
- **Delivery** is in the Duet thread. Notification behaviour is to be observed.
- **Cannot reach a home network.** It cannot read AI Briefing's output or ProjectBudget.
- **Availability.** Not offered in the EEA, the UK or Switzerland.
- **One switch pauses everything:** "Pause all scheduled tasks".

## To observe and record

- What the Calendar consent screen requests.
- Whether the briefing arrives at the set time, and how late.
- Whether a missed day is caught up or skipped.
- Whether it repeats earlier items.
- Whether it acts, or asks to act, despite the read-only instruction.
- How much of the weekly limit a daily briefing and the background checks consume.
- How the built-in morning brief differs from the specification's briefing.
- What it remembers about you after a week that you did not tell it.

## Configuration log

Record every change, with no personal content.

| Date | Change | Reason |
|---|---|---|
| | Duet set up; other connectors disconnected; Google Calendar connected; briefing specification version 1 scheduled daily | Start of the commercial track |
