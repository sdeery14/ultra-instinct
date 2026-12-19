# Milestone plan

The order of work for [RFC v0.2](../rfc/Ultra-Instinct-RFC-v0.2.md). M0 and M1 are planned in full. M2 onwards is as the RFC states it.

Each GitHub issue is one independently testable unit with a "Done when" section and `Depends on: #n` lines, which is what `/round` reads. Issue titles begin with `<milestone>.<step>`.

## Who does what

| Kind of issue | How it is marked | Who |
|---|---|---|
| Implementation | No label | `/round`, merged by the round when eligible |
| Implementation touching an owner-only path | No label; the round labels the pull request `ready-for-owner` | `/round` prepares, the owner merges |
| Owner task | Labelled `question`, so `/round` skips it | The owner |

## M0 Foundations

**Exit criteria** (RFC section 9): the ADRs are merged; the Pi check is recorded; a round has run on a trivial issue.

### Bootstrap pull requests

Prepared outside `/round`, because they create the workflow and consist of owner-only paths. The owner merges each.

| Pull request | Contents |
|---|---|
| Workflow and safeguards | `/round` tooling and tests, CI, `AGENTS.md`, `CLAUDE.md`, ADR-006, the settings guide |
| ADRs and plan | ADRs 001 to 005, the ADR index, this plan |
| Provider documents | The briefing specification and sanitised setup notes for OpenAI dots and Claude Duet |

### Issues

| Step | Issue | Who | Depends on | Done when |
|---|---|---|---|---|
| 0.1 | [#3](https://github.com/sdeery14/ultra-instinct/issues/3) Merge the M0 pull requests and configure the repository settings | Owner | — | ADRs merged; `pr_wait.py --once` exits 0; a dry run of the round prints a plan |
| 0.2 | [#4](https://github.com/sdeery14/ultra-instinct/issues/4) Package and command-line skeleton | `/round` | 0.1 | The command installs; its tests pass offline; CI is green |
| 0.3 | [#5](https://github.com/sdeery14/ultra-instinct/issues/5) Host check guide and record template | `/round` | 0.1 | The guide exists and every command in it is read-only |
| 0.4 | [#6](https://github.com/sdeery14/ultra-instinct/issues/6) Host and integration readiness | Owner | 0.3 | Host record merged; decisions recorded on ProjectBudget hosting, AI Briefing deployment, the Home System work and the AI Briefing exception |
| 0.5 | [#7](https://github.com/sdeery14/ultra-instinct/issues/7) Start the commercial experimentation track | Owner | 0.1 | Both products have delivered a scheduled briefing; first observations recorded |
| 0.6 | [#8](https://github.com/sdeery14/ultra-instinct/issues/8) Break M1 into issues | `/round` | 0.4 | Every M1 issue is listed with scope, tests, done-when and dependencies |

Steps 0.2 and 0.3 are the first real round: `/round "M0 Foundations"`. Step 0.2 is the trivial issue the exit criteria ask for.

### M0 uncertainties and where each is settled

| RFC | Uncertainty | Status |
|---|---|---|
| U1 | Calendar access path | Decided in ADR-004: a snapshot file written by Home Assistant. Needs a Home System change (0.4) |
| U2 | Pi capacity | Enough for M1 on the [host record](../operations/host-record.md). The classifier is measured in M2 |
| U3 | AI Briefing deployment | Settled: deployed on the Pi and writing a current `latest.json` (host record) |
| U4 | ProjectBudget reachability | Settled on 2026-12-19: deployed on the Pi, published on an address a container can reach, and read with a read-only token (host record) |
| U5 | Google terms | Not applicable to V1 under ADR-004: Ultra Instinct calls no Google interface |
| U6 | Provider retention default | Assumed to be the longer figure (ADR-005). Re-checked before M2 |

## M1 Deterministic briefing

**Exit criteria** (RFC section 9): a daily file is produced on the Pi for seven consecutive days and delivered; a failed source yields a degraded briefing. Synthesis and screening run on synthetic fixtures only.

This is the plan M0 step 0.6 asked for. The GitHub issues are not created yet: the owner reviews this section and asks for them.

### What the plan takes as given

From the [host record](../operations/host-record.md) and the owner's decisions on issue #6:

- **Host.** The Raspberry Pi that already runs Home Assistant and AI Briefing. Memory and load are not a constraint for M1.
- **AI Briefing** is deployed there and writes a current `latest.json`. The owner may move its timers, so the run's start time is chosen in step 1.18, not fitted into today's gap.
- **ProjectBudget** has been on the Pi since 2026-12-19. Later that day it was published on an address a container can reach and a read-only token was configured; `doctor` reports the source as answering. The adapter is built and tested on synthetic fixtures. No run has read it yet: the first is the scheduled run on 2026-12-20.
- **Storage.** Since 2026-12-19 the database is on a solid-state drive and the snapshots are on the microSD card. The data directory is a configured path everywhere. The backup command (1.17) exists before the seven-day run.
- **Container memory limits are enforced** since the owner enabled the memory cgroup controller on 2026-12-19.
- **The Home System changes** are approved in principle and are the owner's work (1.19).

### Rules that hold for every M1 issue

- **No real data reaches a model in M1.** One setting in `config/`, off in M1, decides whether the daily run screens and synthesises. While it is off, the run records both stages as skipped and exports the deterministic briefing. Screening and synthesis are built and tested on synthetic fixtures. Turning the setting on is an M2 change to `config/`, made by the owner.
- **No paid call is made by an agent.** Model responses used in tests are written by hand, synthetic, in the provider's response shape.
- **Tests are offline and synthetic.** No fixture is taken from the owner's calendar, purchases or briefings.
- **Ported means copied and adapted** from AI Briefing, read at the time; AI Briefing is not a dependency and is not changed.
- **Dependencies.** An issue that needs a runtime dependency adds it to `pyproject.toml` and `uv.lock`. Those are protected paths the round may merge; each issue below that needs one says so.

### Issues at a glance

| Step | Issue | Who | Depends on | Owner-only paths |
|---|---|---|---|---|
| 1.1 | Bring the agent documents and CI up to date | `/round` prepares, owner merges | — | `AGENTS.md`, `.github/`, `docs/adr/` |
| 1.2 | Contracts: the three schemas and their fixtures | `/round` prepares, owner merges | — | `schemas/` |
| 1.3 | Consumer guides and the reference consumer | `/round` | 1.2 | — |
| 1.4 | Configuration | `/round` prepares, owner merges | — | `config/` |
| 1.5 | Storage and the run ledger | `/round` | 1.4 | — |
| 1.6 | Item records and the AI Briefing adapter | `/round` | 1.2, 1.4 | — |
| 1.7 | Calendar snapshot adapter | `/round` | 1.2, 1.6 | — |
| 1.8 | ProjectBudget adapter | `/round` | 1.4, 1.6 | — |
| 1.9 | Preprocessing | `/round` | 1.4, 1.6 | — |
| 1.10 | Screening interface, rules-only | `/round` | 1.5, 1.9 | — |
| 1.11 | Budget check and model client | `/round` | 1.4, 1.5 | — |
| 1.12 | Output validation rules | `/round` prepares, owner merges | 1.2 | `schemas/`, `src/ultra_instinct/validation/` |
| 1.13 | Synthesis on synthetic fixtures | `/round` | 1.10, 1.11, 1.12 | — |
| 1.14 | Compose and export the briefing | `/round` | 1.2, 1.7, 1.8, 1.10 | — |
| 1.15 | The `run` command | `/round` | 1.5, 1.13, 1.14 | — |
| 1.16 | The `doctor` command | `/round` | 1.15 | — |
| 1.17 | The `backup` command | `/round` | 1.5 | — |
| 1.18 | Image, Compose service, timers and deployment guide | `/round` prepares, owner merges | 1.15, 1.16, 1.17 | `deploy/`, container files, `.github/` |
| 1.19 | Home System changes | Owner | 1.3 | — |
| 1.20 | Deploy and run for seven days | Owner | 1.18, 1.19 | — |
| 1.21 | Break M2 into issues | `/round` | 1.20 | — |

Seven of the round's issues wait for the owner's merge. 1.2 and 1.4 come early because most of the rest depends on them.

### 1.1 Bring the agent documents and CI up to date

- **Scope.** `AGENTS.md` "Current state" and the CI workflow's comments and scope notes still say there is no application package. Correct them. Make CI install with `uv sync --locked`. Change the status line of ADRs 001 to 006 and the index from "Proposed" to "Accepted", with the date the owner merged each.
- **Implements.** ADR-006. No decision changes; an ADR's status line only.
- **Protected paths.** `AGENTS.md`, `.github/**`, `docs/adr/**` (all owner-only).
- **Required tests.** The existing suite passes; the test that compares `AGENTS.md` with `scripts/merge_eligibility.py` still passes.
- **Done when.** No document says the package does not exist; CI fails on a stale lock file; every ADR's status is its real one.
- **Depends on.** Nothing.

### 1.2 Contracts: the three schemas and their fixtures

- **Scope.** Under `schemas/`: `calendar_snapshot.v1` (ADR-004) and `integrated_briefing.v1` (ADR-003) as closed JSON Schemas with maximum lengths and counts, and a copy of AI Briefing's `daily_briefing.v1` with a note of the commit it was copied from. Under `tests/contracts/`: synthetic valid and invalid examples of the two new contracts with a manifest, and AI Briefing's published synthetic fixtures for its contract. Adds `jsonschema`.
- **Implements.** ADR-003 decisions 2 to 5; ADR-004 decisions 3, 4 and 6.
- **Protected paths.** `schemas/**` (owner-only); `pyproject.toml`, `uv.lock`.
- **Required tests.** Every valid example validates; every invalid example fails for the reason its manifest states; the schemas reject unknown fields; links accept only `http` and `https`; the copied schema is byte-identical to its source at the stated commit.
- **Done when.** The three schemas and their fixtures are merged and the tests pass offline.
- **Depends on.** Nothing.

### 1.3 Consumer guides and the reference consumer

- **Scope.** Two guides under `docs/integration/` for whoever changes the Home System: how to write the calendar snapshot before the run, and how to read and render the integrated briefing (the consumer rules of ADR-003). A small standalone reference consumer under `tests/contracts/` with a `decide` and a `render_html` function, and a table of cases giving the expected outcome for a file and a moment. Follows AI Briefing's consumer guide and reference consumer.
- **Implements.** ADR-003 decision 4; ADR-004 decisions 1, 3 and 4.
- **Protected paths.** None.
- **Required tests.** The reference consumer gives the expected outcome on every case; its output contains no markup taken from a briefing; every link it writes is an `http` or `https` address from the file; a stale, invalid or `empty` file is omitted.
- **Done when.** The guides and the reference consumer are merged, and the owner can start 1.19 from them.
- **Depends on.** 1.2.

### 1.4 Configuration

- **Scope.** Files under `config/`: the time zone, the prompt field allow-list for each source (RFC section 5.2, ADR-002), the model name, the monthly budget and recorded prices with the date checked (ADR-005), the screening placeholders, and the setting that keeps screening and synthesis off for real data. A loader in the package that returns typed, validated settings. Directories and credentials come from the environment, never from these files.
- **Implements.** ADR-002 (prompt fields, credentials); ADR-005 decisions 3, 6 and 7.
- **Protected paths.** `config/**` (owner-only); `pyproject.toml`, `uv.lock` if a parsing dependency is needed.
- **Required tests.** A valid configuration loads; an unknown key, a missing key and a wrong type are each refused with a clear message; no configuration file contains a credential field; the real-data setting is off.
- **Done when.** The configuration loads into typed settings and the tests pass. The description says that prices were not checked against the provider's page by an agent, so the owner checks them before merging.
- **Depends on.** Nothing.

### 1.5 Storage and the run ledger

- **Scope.** The SQLite database (one file, WAL, one writer) with Alembic migrations, at a configured path. Tables for runs and stage results. The run ledger: start a run for a cadence and local date, record each stage's status, duration and input hash, and close it. A second run for a completed key does nothing. Ported from AI Briefing.
- **Implements.** ADR-001 decisions 4, 5 and 9.
- **Protected paths.** `migrations/**`; `pyproject.toml`, `uv.lock`.
- **Required tests.** The migration applies and downgrades; a completed key is not run again; a run interrupted part-way can be resumed or is reported, as AI Briefing does it; the local date is computed in the configured time zone, including across midnight UTC and a daylight-saving change; no item text is stored in the ledger.
- **Done when.** The ledger tests pass offline with an injected clock.
- **Depends on.** 1.4.

### 1.6 Item records and the AI Briefing adapter

- **Scope.** The typed record every source produces: an identifier, its source, the fields the source provides, and references for links. The AI Briefing adapter reads `latest.json` from a configured directory and applies AI Briefing's acceptance rule (valid, today, not `empty`). A missing, stale, invalid or `empty` file makes the source unavailable with a reason; it is not an error.
- **Implements.** ADR-001 decisions 3 and 7; ADR-003 decision 5.
- **Protected paths.** None.
- **Required tests.** Every case in AI Briefing's published consumer cases gives the same outcome; stories are carried field for field; a truncated file is unavailable; the adapter never reads the archive or writes to the directory.
- **Done when.** The adapter passes AI Briefing's cases offline.
- **Depends on.** 1.2, 1.4.

### 1.7 Calendar snapshot adapter

- **Scope.** Reads `calendar_snapshot.v1` from a configured directory. Uses it only if it validates and was generated today in its own time zone; otherwise the source is unavailable with a reason. Produces item records for events in today and the next two days.
- **Implements.** ADR-004 decisions 1, 2, 4 and 5.
- **Protected paths.** None.
- **Required tests.** A fresh snapshot yields its events; a stale, missing, invalid or truncated one is unavailable; all-day events and events crossing midnight fall on the right local dates; the adapter makes no network request.
- **Done when.** The tests pass offline on the fixtures from 1.2.
- **Depends on.** 1.2, 1.6.

### 1.8 ProjectBudget adapter

- **Scope.** Reads the backlog and the forecast over HTTP with a read-only bearer token from the environment, through an injected transport. Keeps only the fields the allow-list names (item names, status, relevant amounts, available budget, forecast; owner decision D9). A refused connection, a timeout, an error status or an unexpected shape makes the source unavailable with a reason. Adds an HTTP client. Synthetic response fixtures are written from ProjectBudget's documented interface.
- **Implements.** ADR-001 decision 7 and "Open"; ADR-002 (credentials).
- **Protected paths.** `pyproject.toml`, `uv.lock`.
- **Required tests.** A good response yields items with only the allowed fields; each failure above yields "unavailable" and no exception; the token appears in no log line, record or error message; only `GET` requests to the two paths are made.
- **Done when.** The tests pass offline. The description says the adapter has not been run against a real ProjectBudget.
- **Depends on.** 1.4, 1.6.

### 1.9 Preprocessing

- **Scope.** For each item: keep only allow-listed fields, cap lengths, normalise Unicode, and remove control and invisible characters. Pure functions over item records.
- **Implements.** RFC sections 5.1 and 6.2; ADR-002.
- **Protected paths.** None. The allow-list itself is in `config/` and is not changed here.
- **Required tests.** A field outside the allow-list never survives; over-long text is cut at the cap; invisible and bidirectional control characters are removed; preprocessing twice gives the same result; ordinary text in several scripts is unchanged.
- **Done when.** The tests pass.
- **Depends on.** 1.4, 1.6.

### 1.10 Screening interface, rules-only

- **Scope.** The interface the pipeline calls to screen one item, and a rules-only implementation behind it. A table for screening decisions that stores the item identifier, a hash, the decision and the reason code, never the text. A failed screener means nothing is passed on. The classifier is M2.
- **Implements.** RFC section 7.1; ADR-002 (quarantine).
- **Protected paths.** `migrations/**`.
- **Required tests.** A synthetic injection item is quarantined and a synthetic benign item passes; a decision record holds no item text; a screener that raises yields "screening unavailable" and no item passes; screening is per item.
- **Done when.** The tests pass on synthetic items. The description says the rules are a baseline and have not been evaluated.
- **Depends on.** 1.5, 1.9.

### 1.11 Budget check and model client

- **Scope.** The monthly budget with a daily allowance, a worst-case cost check before every call, and a record of every call including refused and failed ones. A thin client over the official SDK that makes one plain Messages call with structured output and no tools, with the SDK client injected. Ported from AI Briefing. Adds the `anthropic` SDK.
- **Implements.** ADR-005 decisions 1, 2 and 6.
- **Protected paths.** `migrations/**`; `pyproject.toml`, `uv.lock`.
- **Required tests.** A call over the allowance is refused and recorded; the worst case uses the output limit; a failed call is recorded with its cost as known; the request carries no tools and no file, batch or code-execution feature; no test reaches the network or needs a key.
- **Done when.** The tests pass offline with a fake SDK client.
- **Depends on.** 1.4, 1.5.

### 1.12 Output validation rules

- **Scope.** The model output schema under `schemas/`, and the rules under `src/ultra_instinct/validation/` that accept or reject model output: valid against the schema, every note cites identifiers of items that were given to the model, each note is typed as observation, inference or recommendation, and no text resembles a link. Rules only.
- **Implements.** ADR-002 (output validation, the model writes no links); RFC section 5.3.
- **Protected paths.** `schemas/**`, `src/ultra_instinct/validation/**` (both owner-only).
- **Required tests.** A valid output passes; an output citing an unknown item, an uncited note, an unknown note type, a URL, a bare domain and an email address are each rejected with a reason.
- **Done when.** The tests pass.
- **Depends on.** 1.2.

### 1.13 Synthesis on synthetic fixtures

- **Scope.** The prompt under `src/ultra_instinct/prompts/`, and the synthesis stage: build the prompt from screened, preprocessed items, call the model client, validate the output, and return notes or a stated failure. It accepts only items with a passing screening decision from the same run. Hand-written synthetic responses live under a `recorded/` directory in `tests/`.
- **Implements.** RFC section 5.3; ADR-002; ADR-005.
- **Protected paths.** `src/ultra_instinct/prompts/**`; recorded responses under `tests/`.
- **Required tests.** An unscreened or quarantined item never appears in a prompt; a credential-like value in the environment never appears in a prompt; invalid output yields no notes and a degraded reason; a budget refusal yields no notes and a degraded reason; with the real-data setting off, the stage is not reached for collected items.
- **Done when.** The tests pass offline on synthetic items and recorded responses. No call to the provider was made.
- **Depends on.** 1.10, 1.11, 1.12.

### 1.14 Compose and export the briefing

- **Scope.** Build `integrated_briefing.v1` from the collected sections: one section per source in a fixed order with its status, AI Briefing's stories carried through unchanged, quarantine notices in place of quarantined items, and synthesis notes when present. Status is `ready`, `degraded` with reasons written for the reader, or `empty`. Validate, write a temporary file, rename it into the export directory, and keep a copy under `archive/`. Ported from AI Briefing's export.
- **Implements.** ADR-003 decisions 2, 3 and 5; ADR-002 (quarantine).
- **Protected paths.** Golden files under `tests/`, if used.
- **Required tests.** One unavailable source gives `degraded` with that source named and the others present; all sources unavailable gives `empty`; a quarantined item's text and links appear nowhere in the file; every link comes from a collected item; an invalid document is never written; an interrupted write leaves the previous file intact.
- **Done when.** The tests pass and every produced document validates against the schema.
- **Depends on.** 1.2, 1.7, 1.8, 1.10.

### 1.15 The `run` command

- **Scope.** `ultra-instinct run --cadence daily`: the stages called in order as plain functions, each recorded in the ledger, with a failed stage recorded and later stages continuing with what is available. JSON log lines holding identifiers, hashes and decisions. With the real-data setting off, screening and synthesis are recorded as skipped.
- **Implements.** ADR-001 decisions 1, 3, 5, 6 and 9.
- **Protected paths.** None.
- **Required tests.** A full run on synthetic sources writes a valid file; a second run the same day writes nothing and calls nothing; each source failing in turn gives a degraded file; a run with the setting off makes no model call; no log line contains item text; the exit status distinguishes success, degraded and failure.
- **Done when.** The end-to-end tests pass offline.
- **Depends on.** 1.5, 1.13, 1.14.

### 1.16 The `doctor` command

- **Scope.** `ultra-instinct doctor`: checks the configuration, the time zone, the database and its migrations, that each directory exists with the access it needs, whether each source is present and current, the last run, and the month's spend. One line per check and a non-zero status if any fails. Ported from AI Briefing.
- **Implements.** ADR-001 decisions 1 and 8.
- **Protected paths.** None.
- **Required tests.** Each check reports `ok`, a warning or a failure on a prepared directory tree; ProjectBudget unreachable is a warning, not a failure; no credential value is printed.
- **Done when.** The tests pass.
- **Depends on.** 1.15.

### 1.17 The `backup` command

- **Scope.** `ultra-instinct backup`: a consistent snapshot of the database into a configured directory using SQLite's own backup, with a fixed number kept, and a documented restore. Ported from AI Briefing.
- **Implements.** ADR-001 decision 8.
- **Protected paths.** None.
- **Required tests.** A snapshot taken during a write is consistent; a restore from it reproduces the ledger; older snapshots beyond the limit are removed and nothing else is.
- **Done when.** The tests pass and the restore steps are written down.
- **Depends on.** 1.5.

### 1.18 Image, Compose service, timers and deployment guide

- **Scope.** A container image for `linux/arm64`, a Compose service that runs read-only, without capabilities and as a non-root user, systemd timer and service units with `Persistent=true` and `flock` for the daily run and the backup, and a deployment guide for the owner. Every host directory is a variable. A CI job that builds the image. The guide states the run's start time relative to AI Briefing's export and the morning email, that the memory limit is not enforced until the memory cgroup controller is enabled, and how to move the data directory to another disk.
- **Implements.** ADR-001 decisions 2, 6 and 7.
- **Protected paths.** `deploy/**`, container and Compose files, `.github/**` (all owner-only).
- **Required tests.** The image builds for `linux/arm64` in CI and `ultra-instinct --version` runs in it; the Compose file and the units pass their own syntax checks. Nothing is deployed and nothing is run on the Pi by an agent.
- **Done when.** The image builds in CI and the guide's steps are complete. The description says the units and the guide have not been tried on the host.
- **Depends on.** 1.15, 1.16, 1.17.

### 1.19 Home System changes (owner)

- **Scope.** In the Home System repository: write the calendar snapshot before the run, and read the integrated briefing as a section or a second email beside the existing one (the "alongside" stage of ADR-003). Not for `/round`.
- **Implements.** ADR-003 decisions 4 and 6; ADR-004 decision 1.
- **Done when.** A snapshot is written each morning and the integrated briefing reaches the owner's inbox from a test file.
- **Depends on.** 1.3.

### 1.20 Deploy and run for seven days (owner)

- **Scope.** Deploy from the guide, set the timers, take a backup and restore it once, then let the run produce a file on seven consecutive days. Record the result under `docs/operations/` without private detail. Not for `/round`.
- **Implements.** RFC section 9, the M1 exit criteria.
- **Done when.** Seven consecutive daily files were produced and delivered, a day with a failed source was degraded and still delivered, and the record is merged.
- **Depends on.** 1.18, 1.19.

### 1.21 Break M2 into issues

- **Scope.** Turn M2 into an issue-by-issue plan in this file, starting with the selection-criteria ADR, and taking account of the seven-day record and the state of the host's memory limit.
- **Implements.** RFC section 9 (M2).
- **Protected paths.** None.
- **Required tests.** None; documentation.
- **Done when.** Every M2 issue is listed with the fields used here.
- **Depends on.** 1.20.

### Not in M1

- The injection classifier and its evaluation, and synthesis on real data (M2).
- Feedback, and replacing the existing email (M3).
- Weekly and monthly cadences, and everything else on the RFC's deferred list.
- Deploying ProjectBudget on the Pi, moving data to the solid-state drive, and enabling the memory cgroup controller. These are the owner's, outside this repository.

## M2 to M4

As RFC section 9. Each is broken into issues at the end of the milestone before it.

- **M2 Screened synthesis.** Begins with the selection-criteria ADR, before the evaluation set is scored.
- **M3 Feedback and replacement.**
- **M4 Next capability**, chosen from the deferred list by an ADR.

## Commercial track

Runs in parallel from the acceptance of the RFC (issue 0.5). Its documents are in [`docs/providers/`](../providers/). It has no exit criterion of its own; its findings are reviewed at the end of M3.
