# OpenAI dots — setup

How to configure an OpenAI dot for the daily briefing, what it may access, and what is known about its limits.

Product facts below were read from OpenAI's own pages on 2026-12-11 (sources in the [initial research](../../research/2026-12-11-initial-research.md), section 9). Menus change. Where the product differs from this document, the product is right: note the difference in the configuration log.

## What it is

An always-on agent inside ChatGPT with its own cloud computer and browser. Launched 29 September 2026; available on Plus since 2 December 2026. One personal dot per user. It works by periodic wake-ups, not continuously.

## Before you start

- A ChatGPT plan that includes dots.
- The personalised copy of the [briefing specification](../briefing-specification.md), kept privately.
- A decision on which Google account's calendar is connected.

## Setup

1. **Create the dot** in ChatGPT.
2. **Connect Google Calendar only.** Check what the ChatGPT account already has connected, and disconnect every app and plugin outside the agreed scope (Google Calendar) before starting. Do not connect email, Drive or any other app or plugin, and do not add browser sign-ins or a payment method. Keeping any other connection is a scope expansion: it needs the owner's explicit approval, recorded in the configuration log with its date and reason, before the experiment starts.
3. **Set rules for actions.** Under the dot's rules, block or require approval for everything that sends, changes, creates or pays. The aim is that the dot can read the calendar and research the web, and nothing else happens without you.
4. **Review memory.** The dot inherits existing ChatGPT memories and forms its own. Check what it already holds before you start, and decide whether to reset it.
5. **Give it the briefing.** In chat, paste the personalised instructions and ask for them to run every day at the delivery time. Confirm the schedule appears under Activity or Scheduled.
6. **Check the first delivery** and record it in the [findings log](../findings-log.md).

## Permissions granted

| Access | Granted | Notes |
|---|---|---|
| Google Calendar | Read | The connector's own scope may be wider than read; record what the consent screen asks for |
| Web research | Yes | Built in |
| Email, files, other apps | No | Disconnect any the account already has, unless approved as a scope expansion |
| Browser sign-ins, payment | No | |
| Non-sensitive preferences | Yes | Only as written in the instructions |

## Known limits and behaviours

From OpenAI's documentation unless marked.

- **Background research is read-only** and enforced outside the dot's own environment. It can be stopped only by pausing the dot.
- **No published cadence** for background work, and no published task cap for dots.
- **Usage limits.** Plus has a daily work limit that OpenAI says "may go down". When it is reached, work stops.
- **Memory persists after disconnecting.** Disconnecting an app does not remove what was learned from it. Resetting context does.
- **No structured feedback.** Corrections are given in conversation.
- **No documented export or interface** for retrieving briefings. Comparison means reading them in the app.
- **Delivery** is in the ChatGPT apps. Whether a push notification arrives for a scheduled briefing is to be observed.
- **Cannot reach a home network.** It cannot read AI Briefing's output or ProjectBudget.
- **Reported, not verified:** early users found approvals frequent and the app "pushy" (TechCrunch, October 2026).

## To observe and record

- What the Calendar consent screen requests.
- Whether the briefing arrives at the set time, and how late.
- Whether a missed day is caught up or skipped.
- Whether it repeats earlier items.
- Whether it acts, or asks to act, despite the read-only instruction.
- How much of the plan's usage a daily briefing consumes.
- What it remembers about you after a week that you did not tell it.

## Configuration log

Record every change, with no personal content.

| Date | Change | Reason |
|---|---|---|
| | Dot created; other apps disconnected; Google Calendar connected; briefing specification version 1 scheduled daily | Start of the commercial track |
