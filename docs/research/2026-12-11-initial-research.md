# Ultra Instinct — initial research report

- Date: 2026-12-11
- Status: research input to RFC v0.1 (PR #1); nothing here is an accepted decision
- Companions: [RFC v0.1 review](2026-12-11-rfc-v0.1-review.md), [follow-up research](2026-12-11-screening-calendar-data-handling.md)

## How to read this

Every claim carries one of these labels:

| Label | Meaning |
| --- | --- |
| **Verified** | Read from a primary source on 2026-12-11: an official page, a project's own repository, or the code of a sibling repository |
| **Reported** | Secondary source only (press, reviews, search snippets) |
| **Inferred** | A conclusion drawn from verified facts, not stated by any source |
| **Proposed** | A recommendation of this report |

Web pages were read through a tool that summarises them, so quoted wording should be re-checked against the page before it is cited elsewhere. Items that could not be verified are collected in section 8.

## 1. Summary

1. **Both commercial comparators exist and both are periodic, not continuous.** OpenAI's product is officially "dots" (not "ChatGPT Dot"). Claude Duet checks connected apps "every few hours" specifically to conserve usage. Neither vendor describes a continuously running model. (Verified)
2. **No open-source always-on agent is worth taking as a dependency.** OpenClaw, Hermes Agent, nanobot and the rest are long-lived gateway daemons built for inbound chat, with a scheduler inside. A read-only briefing has no inbound channel. (Verified facts, inferred conclusion)
3. **The simplest architecture that meets the RFC's requirements is a scheduled one-shot pipeline:** an OS timer starts a process that collects in code, makes a small number of tool-less model calls, writes a run record, delivers, and exits. (Proposed)
4. **`ai-briefing` is far ahead of what the RFC assumes.** Its daily pipeline and `daily_briefing.v1` export contract are on `main`. It has not visibly been deployed yet, and its consumer guide forbids putting briefing text into a model prompt. (Verified, deployment status inferred)
5. **`project-budget` v0.1.0 is consumable today** through two read-only API endpoints. (Verified)
6. **`open-shopper` does not exist** locally or on the owner's GitHub account. (Verified)
7. **Most of what Ultra Instinct needs operationally already exists in `ai-briefing`** and can be copied: run ledger, budget enforcement, degraded status, blind comparison, deployment pattern, and the `/round` workflow. (Verified)

## 2. Commercial always-on agents

### 2.1 OpenAI dots and Claude Duet

| | OpenAI dots | Claude Duet |
| --- | --- | --- |
| Launch | 29 Sep 2026; Plus worldwide from 2 Dec 2026 | 21 Oct 2026 preview; out of preview 10 Dec 2026 |
| Availability | Plus, Pro, Business, Enterprise; one personal dot per user | Pro, Max, Ultra, Team; 153 countries, not EEA, UK or Switzerland |
| Price | Included in plan; Plus has a daily work limit that "may go down" | Included; background work counts toward the weekly limit |
| Proactive work | Background "proactive research" with read-only tools, "on a cadence" (interval unpublished) | Morning brief plus checks "every few hours"; "may not catch urgent items right away" |
| Scheduling | Requested in chat, managed under Activity / Scheduled | Requested in chat, e.g. "Every Friday at 3 pm"; one switch pauses all |
| Memory | ChatGPT memories plus its own notes; resettable | Account memory, skills, past-chat search; resettable |
| Connectors | Google, Microsoft, iCloud mail and calendar, Drive, a large plugin directory; custom MCP not mentioned | "Over 6,000 connectors and plugins" including Gmail, Calendar, Drive |
| Delivery | ChatGPT apps, Slack; texting in limited beta | Single thread in the Duet apps; "notifications" |
| Feedback | Corrections in conversation; no structured rating | Tell it what you want to hear about |
| Actions | Rules: allow, require approval, block; separate auto-review | Approval cards; payment always asks |
| Export or API | Not documented | Not documented |

All rows are Verified from the vendors' launch posts and help articles (section 9) except the dots cadence, which is Reported (TechCrunch).

Points that matter for the RFC:

- **Implementation.** Each agent gets its own cloud computer and browser and is woken periodically. OpenAI enforces read-only tools for background work in code, outside the agent's environment. (Verified)
- **Data persistence.** In both products, disconnecting an app leaves what was already read in memory. (Verified)
- **Prompt injection.** Anthropic states Duet "may be affected by prompt injection" from emails and web pages. (Verified)
- **Quota.** Background polling consumes the shared plan allowance in Duet; at the limit the brief pauses. (Verified)
- **No local reach.** Neither product is documented as able to read a file on a home server or call a service on `localhost`. This is where a custom build can differ. (Inferred)
- **No export.** With no documented API, comparison outputs must be copied out by hand. (Inferred)

### 2.2 Lineage and other comparators

- ChatGPT Scheduled Tasks remains a separate feature: 5 active tasks on Plus, at most hourly, start times within about five minutes of schedule. (Verified)
- ChatGPT Pulse (Sep 2025) was a scheduled overnight batch delivering daily cards. Its reported retirement in June 2026 is unverified.
- Claude Code cloud scheduled tasks (formerly routines) run on a fresh clone in Anthropic's cloud with a one-hour minimum interval. They cannot see home-server data. (Verified)
- Gemini Spark, Meta Muse and Microsoft Copilot Cowork are comparable hosted agents. (Reported; not researched further)

## 3. Open-source agents and reusable software

### 3.1 Agent products

| Project | Licence | How "always-on" works | Verdict |
| --- | --- | --- | --- |
| OpenClaw | MIT | Gateway daemon with internal scheduler; heartbeat is now an ordinary scheduled job, off by default | Patterns only |
| Hermes Agent | MIT | Single gateway process with built-in cron | Patterns only |
| nanobot | MIT | Background gateway; small Python codebase | Read for ideas |
| NanoClaw | MIT | Host process; container per session; "script gates" skip the model when there is no work | Patterns only |
| Letta | Apache-2.0 | A server, not a scheduler | Avoid |
| Khoj | AGPL-3.0 | Server with scheduled automations; last release March 2026 | Avoid |
| n8n | Sustainable Use (not OSI) | Server with triggers | Avoid as a base |
| Huginn, Agent Zero, Leon | MIT | Server or container; heavier or broader than needed | Avoid |

Facts are Verified from each repository; verdicts are Proposed.

**Security record.** OpenClaw's advisory list runs to roughly 700 entries, with high-severity items as recently as 19 Nov 2026 (Verified). Malicious marketplace skills and exposed gateways are widely reported (Reported). The lesson for Ultra Instinct: no inbound gateway, no third-party skill marketplace, no shell tool. (Proposed)

**Patterns worth copying.** Markdown memory files; a code check before waking the model; an isolated session per job; an explicit "nothing to report" result. (Proposed)

### 3.2 Building blocks

| Need | Recommendation | Reason |
| --- | --- | --- |
| Model calls | Official `anthropic` SDK with schema-constrained output, as `ai-briefing` does | No tool loop is needed for a fixed pipeline |
| Agent loop | Defer. Pydantic AI (MIT) or the Claude Agent SDK if open-ended research is added later | An agent loop solves a problem v1 does not have |
| Scheduling | systemd timers with `Persistent=true` | Already used by `ai-briefing`; no new moving parts |
| Durable execution (Temporal, DBOS, Prefect, Inngest, Restate) | Avoid | Built for long or many-step workflows; a briefing is minutes long and re-runnable |
| GitHub Actions cron | Avoid as primary | Delays and dropped runs are documented; disabled after 60 days of inactivity in public repos; cannot reach home data |
| Memory | Markdown or YAML preferences file plus SQLite | What the surveyed agents actually use |
| mem0, Graphiti, vector stores | Avoid for now | Extra services with no demonstrated need at single-user scale |
| Observability | Run ledger rows plus JSON logs | OpenTelemetry GenAI conventions are still in development status |
| Evaluation tooling | `ai-briefing`'s comparison module; Inspect AI or promptfoo later | Reuse before adopting |
| Delivery | Email or ntfy, plus a local HTML archive | Outbound only; nothing listens on the network |
| Weather | Open-Meteo or the NWS API | Free, simple terms |
| Events | Ticketmaster Discovery later; Eventbrite has no public search | — |

Facts are Verified from project repositories and documentation; recommendations are Proposed.

**A Google Workspace risk to resolve first.** A Workspace Updates post (24 Nov 2026) says technical enforcement begins 1 Feb 2027, after which AI agents "must use Workspace MCP servers or the Workspace CLI" instead of calling Workspace REST APIs directly. It does not say whether personal accounts or deterministic scripts are covered. Read the post in full before choosing how to read the calendar. (Verified that the post says this; scope unverified) The [follow-up research](2026-12-11-screening-calendar-data-handling.md) read the post and its linked terms: the documented consequence is a quota tier, not a block.

## 4. Architectural patterns

### 4.1 What the sources say

- **Workflows before agents.** Anthropic distinguishes workflows (predefined code paths) from agents (model directs its own tool use) and advises "finding the simplest solution possible". A briefing is a workflow: per-source sections, then synthesis. (Verified; the mapping is inferred)
- **Heartbeats cost a model call per tick.** They are justified only for monitoring with unknown timing. OpenClaw itself routes exact-time reports through scheduled jobs. (Verified facts, inferred conclusion)
- **Scheduler catch-up fires once.** systemd `Persistent=` triggers one run after downtime, however many periods were missed. The application must decide which periods to produce. (Verified)
- **Idempotency by period.** DBOS keys scheduled workflows on schedule name plus scheduled time. A SQLite table with a unique `(cadence, period)` key gives the same guarantee. (Verified; the SQLite equivalent is proposed)
- **State between runs is explicit artifacts.** Anthropic's long-running-agent guidance uses progress files, not carried-over conversation. Prompt caches expire within an hour, so they do not span daily runs. (Verified)
- **Files may be enough for memory.** Letta reports a plain filesystem agent beating a graph memory product on a recall benchmark. (Reported; the page could not be fetched)
- **MCP is for interactive agents.** In a fixed pipeline the code decides what to fetch, so the model needs no tools and direct read-only clients are simpler. (Inferred from Anthropic's and Armin Ronacher's posts)
- **Security is structural.** The "lethal trifecta" (private data, untrusted content, external communication) and Meta's "Rule of Two" both say to remove one leg, not to filter. Published injection defences fail under adaptive attack. (Verified)
- **Evaluation.** Anthropic recommends 20 to 50 tasks drawn from real failures, human-calibrated judges, and paired comparisons with reported uncertainty. No benchmark evaluates briefing quality. (Verified)

### 4.2 Alternatives

| Option | What it is | For | Against |
| --- | --- | --- | --- |
| **A. Commercial agent only** | Configure Duet or a dot; build nothing | Zero build cost; huge connector catalogue | No reach to local data; no run records, budgets or export; not open source |
| **B. Scheduled one-shot pipeline** | Timer starts a process: collect, model calls without tools, record, deliver, exit | Meets every RFC requirement; matches sibling projects; smallest attack surface | Latency equals the schedule; no conversation |
| **C. B plus a bounded agent step** | One stage runs a tool loop with turn and cost limits for open-ended research | Adds discovery where a fixed plan is too rigid | Reintroduces tool-use risk; harder to test |
| **D. Long-lived daemon with heartbeat** | OpenClaw-style gateway | Inbound chat; sub-hour reaction | A process to keep alive and secure; a model call per tick |
| **E. Durable-execution engine** | Temporal or DBOS workflows | Multi-hour runs; waits for human approval | A server or Postgres for a job that takes minutes |
| **F. Vendor-hosted scheduled runs** | Claude cloud scheduled tasks, Managed Agents, GitHub Actions | No host to maintain | Cannot reach home data; personal secrets leave the machine |

### 4.3 Recommendation

Adopt **B** for the first release. (Proposed)

```
OS timer  ->  ultra-instinct run --cadence daily
                1. open run record for (cadence, period); exit if already complete
                2. collect   - code only; one adapter per source; per-source status
                3. digest    - per-source structured summary where needed; no tools
                4. synthesise - one schema-constrained model call; no tools
                5. validate  - every link must come from collected data
                6. deliver   - outbound only; archive locally
                7. close run record with tokens, cost, duration, status
```

- **Storage:** one SQLite file for runs, model calls, delivered items and feedback; one human-editable preferences file.
- **Cross-cadence state:** weekly and monthly runs read stored daily items, not raw sources.
- **Move to C** when a named use case needs research the fixed plan cannot do.
- **Move to D** only when a named use case needs inbound chat or reaction faster than an hourly timer. Note that the commercial products do not offer this either.

## 5. Integration with existing projects

### 5.1 ai-briefing

- **Status.** `ai-briefing run` works end to end on `main`: collect, screen, assess, compose, export. Milestone M2 is mostly merged. The repository's README still says no briefing functionality exists; it is stale. (Verified)
- **Not yet deployed.** No host record was found, so the Raspberry Pi deployment appears not to have happened. (Inferred)
- **Contract.** A consumer reads one file, `latest.json`, validated against `schemas/daily_briefing.v1.schema.json`: up to five stories with headline, summary, why it matters, confidence and evidence links, plus a watchlist and a `ready`, `degraded` or `empty` status. (Verified)
- **Ready-made consumer.** `tests/contracts/reference_consumer.py` and its fixtures are written to be copied. (Verified)
- **Feedback.** `feedback_event.v1` (one JSON file per event dropped into a directory) is implemented in open PR #68, not yet on `main`. (Verified)
- **Daily only.** There is no weekly or monthly artefact. (Verified)
- **A rule that conflicts with the RFC.** `docs/integration/home-assistant-consumer.md` line 90: "Never put any briefing content into a model prompt", because the text originates on the open web and the consumer's model call holds personal context. Cross-domain synthesis does exactly that. (Verified)
- **Reusable by copy:** the job ledger (`storage/jobs.py`), budget enforcement (`llm/budget.py`), degraded-status model, atomic export, `doctor`, backup, the blind-comparison module, and the timer plus `flock` plus one-shot container deployment. The package is unpublished, so copying is the realistic route. (Verified; route inferred)

### 5.2 project-budget

- **Status.** v0.1.0 released; a single-process FastAPI server on `127.0.0.1:8000` with SQLite. (Verified)
- **Simplest interface.** Two authenticated GET requests with a read-only bearer token:

| Briefing need | Endpoint and fields |
| --- | --- |
| Purchase priorities | `/api/v1/backlog` `rows[]` |
| What needs a price | `/api/v1/backlog` `unpriced[]` |
| What is on order | `/api/v1/backlog` `on_order`, `committed` |
| Budget status | `/api/v1/forecast` `spendable`, `blocked`, `balance_stale` |
| Purchasing roadmap | `/api/v1/forecast` `months[]` |

- **MCP adds nothing here.** `projectbudget mcp` is a thin client over the same API. (Verified; conclusion inferred)
- **Constraint.** The server must be running and reachable from wherever Ultra Instinct runs. (Verified)

### 5.3 open-shopper

It does not exist: not in the local projects folder, not among the owner's GitHub repositories, and not referenced in `ai-briefing` or `project-budget`. In `project-budget`, price scraping is on the binding deferred list (ADR-011). If built, its natural output is price estimates posted to `project-budget`, which Ultra Instinct would then read from the backlog. (Verified; the last sentence is inferred)

### 5.4 Earlier attempt: personal-ai-assistant

The owner's public `personal-ai-assistant` (Jan to Mar 2026) built multi-user auth, a knowledge graph, a custom frontend and evaluation dashboards. Its only real-world integration was weather; Google integrations were still unbuilt at feature 020. The visible lesson is integrations and daily use first, infrastructure second. (Verified facts, inferred lesson)

## 6. Context, memory, tools, evaluation, observability

All of this section is Proposed, built on the sources in section 4.

- **Context.** Each run starts fresh. Give the synthesis step compact structured inputs and a short list of recently delivered items for novelty filtering.
- **Memory.** A preferences file whose entries carry provenance (which feedback, when) and a last-confirmed date. Updates are proposed as a diff the owner approves; an injected instruction must not be able to write memory.
- **Tools.** No model-driven tools in v1. Source adapters are plain read-only clients with the narrowest scope each provider offers.
- **Untrusted content.** With no tools and no outbound channel the model can address, the remaining risks are misleading text and malicious links reaching the reader. Allow only links present in collected data; render no remote images.
- **Budget.** Copy `ai-briefing`'s approach: a monthly cap, a daily allowance, a worst-case check before each call, recorded refusals.
- **Observability.** The run ledger is the trace: per step, record model, tokens, cost, duration, status, prompt version and an input hash.
- **Evaluation.** Code-checked properties first (every claim cites a collected item, links resolve, no repeats, cost). Owner judgment second. Model judges only after calibration against the owner's labels.

## 7. Reusing the development workflow

- **Copy from `ai-briefing`, not `project-budget`.** `ai-briefing`'s `/round` is the later version: it adds issue planning, an outcome decision script, and a single definition of owner-only paths. (Verified)
- **What to copy:** `.claude/skills/round/`, `scripts/round_lib.py`, `round_plan.py`, `round_outcome.py`, `pr_wait.py`, `review_threads.py`, `merge_eligibility.py`, `offline_guard.py`, `tests/tooling/`, the CI workflow, the `AGENTS.md` and `CLAUDE.md` skeleton, and the repository safeguards document. (Verified)
- **What to adapt:** repository name, allowed authors and check names in `config.json`; protected path patterns; the project-specific review categories in `AGENTS.md`. (Verified)
- **Owner-only setup:** a branch ruleset, required checks, and two labels. Codex review is already active on this repository (it commented on PR #1). (Verified)
- **Known defect to fix before copying:** `ai-briefing`'s informational `Merge eligibility` workflow has failed at startup on its last eight runs. (Verified)
- **Lessons recorded in `ai-briefing`'s own ADRs** (Verified):
  - Owner-merges-everything was unworkable within days (ADR-013).
  - A two-fix-round limit stalled pull requests on trivial findings (ADR-014).
  - A benchmark used as a gate, and tracing on every stage, were over-scoped and cut back (ADR-007, ADR-009).
  - A time-gated validation was dropped once build criteria passed (ADR-015).
- **Process weight.** `ai-briefing` produced 15 ADRs and about 19,000 lines of tests for 10,000 lines of source in 15 days. More than half of merged pull requests still needed the owner. (Verified)
- **Proposed for Ultra Instinct:** start with the ADR-013 and ADR-014 rules already in place, a narrower owner-only path list, and `project-budget`'s binding deferred list (ADR-011) as the guard against over-building.

## 8. Not verified

- The published cadence of dots' proactive research, and numeric usage limits for either commercial product.
- Whether either product can use a custom connector to reach a private service.
- Push or email notification settings, and Duet's training-data policy.
- Whether the Google Workspace enforcement covers personal accounts or non-agent scripts.
- Letta's memory benchmark figures (page returned an error).
- That `ai-briefing` is not deployed (absence of a record, not a statement).
- A Linux arm64 build of the Claude Agent SDK; DBOS support for SQLite.
- Exact counts in reports of OpenClaw marketplace malware and exposed gateways.

## 9. Sources

Commercial products
- https://openai.com/index/introducing-dots/
- https://openai.com/index/bringing-dots-to-more-people-in-chatgpt/
- https://openai.com/index/how-we-build-safety-security-and-privacy-into-dots/
- https://help.openai.com/en/articles/20001530-getting-started-with-your-dot
- https://help.openai.com/en/articles/10291617-scheduled-tasks-in-chatgpt
- https://claude.com/blog/claude-duet
- https://support.claude.com/en/articles/17631495-get-started-with-claude-duet.md
- https://code.claude.com/docs/en/routines.md
- https://techcrunch.com/2026/10/26/how-openai-turned-its-coding-tools-into-dots-an-always-on-personal-assistant/
- https://every.to/personal-agents-comparison

Open-source projects and building blocks
- https://github.com/openclaw/openclaw and https://docs.openclaw.ai/gateway/heartbeat
- https://github.com/openclaw/openclaw/security/advisories
- https://github.com/NousResearch/hermes-agent
- https://github.com/HKUDS/nanobot
- https://github.com/qwibitai/nanoclaw
- https://github.com/letta-ai/letta
- https://github.com/khoj-ai/khoj
- https://github.com/pydantic/pydantic-ai
- https://code.claude.com/docs/en/headless
- https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows
- https://workspaceupdates.googleblog.com/2026/11/mcp-servers-cli-standardized-usage-tiers-now-available.html
- https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool
- https://github.com/open-telemetry/semantic-conventions-genai

Patterns, security and evaluation
- https://www.anthropic.com/engineering/building-effective-agents
- https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents
- https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents
- https://www.anthropic.com/engineering/code-execution-with-mcp
- https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents
- https://www.anthropic.com/research/statistical-approach-to-model-evals
- https://www.langchain.com/blog/introducing-ambient-agents
- https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html
- https://docs.dbos.dev/python/tutorials/scheduled-workflows
- https://docs.temporal.io/schedule
- https://lucumr.pocoo.org/2025/7/3/tools/
- https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/
- https://simonwillison.net/2025/Jun/13/prompt-injection-design-patterns/
- https://simonwillison.net/2025/Nov/2/new-prompt-injection-papers/
- https://ai.meta.com/blog/practical-ai-agent-security/
- https://arxiv.org/abs/2503.18813

Sibling repositories (read locally)
- `ai-briefing`: `docs/adr/`, `docs/integration/home-assistant-consumer.md`, `schemas/`, `deploy/`, `.claude/skills/round/`, `scripts/`
- `project-budget`: `docs/adr/`, `docs/operations.md`, `src/projectbudget/api/`, `.claude/skills/round/`, `scripts/`
