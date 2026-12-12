# Milestone plan

The order of work for [RFC v0.2](../rfc/Ultra-Instinct-RFC-v0.2.md). M0 is planned in full. M1 is an outline until M0 issue 0.6 turns it into issues. M2 onwards is as the RFC states it.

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
| U2 | Pi capacity | Open until the host record (0.4) |
| U3 | AI Briefing deployment | Open; the owner confirms timing (0.4). Development uses contract fixtures meanwhile |
| U4 | ProjectBudget reachability | Open: it is not reachable from the Pi today. The owner decides where it runs (0.4) |
| U5 | Google terms | Not applicable to V1 under ADR-004: Ultra Instinct calls no Google interface |
| U6 | Provider retention default | Assumed to be the longer figure (ADR-005). Re-checked before M2 |

## M1 Deterministic briefing (outline)

**Exit criteria** (RFC section 9): a daily file is produced on the Pi for seven consecutive days and delivered; a failed source yields a degraded briefing. Synthesis and screening run on synthetic fixtures only.

Provisional units, in dependency order. Step 0.6 fixes the list.

| Unit | Notes | Owner-only paths |
|---|---|---|
| Contracts: `integrated_briefing.v1` and `calendar_snapshot.v1` schemas with synthetic fixtures | Unblocks the Home System work | `schemas/` |
| Configuration: loading, the prompt field allow-list, model and budget | | `config/` |
| Storage: SQLite, migrations, the run ledger keyed on cadence and local date | Ported from AI Briefing | — |
| Source adapter: AI Briefing `latest.json`, using its reference consumer's acceptance rule | Tested against AI Briefing's published fixtures | — |
| Source adapter: calendar snapshot | | — |
| Source adapter: ProjectBudget backlog and forecast | Unavailable is a normal result | — |
| Preprocessing: field allow-list, length caps, Unicode normalisation | | — |
| Screening interface with a rules-only implementation, on fixtures | The classifier arrives in M2 | — |
| Model client and budget check | Ported from AI Briefing | — |
| Synthesis on synthetic fixtures, with output validation | No real data reaches a model in M1 | `src/ultra_instinct/validation/`, `schemas/` |
| Export: atomic `latest.json` and archive; degraded and empty statuses | | — |
| `run` and `doctor` commands | | — |
| Container image, Compose service and timers | | `deploy/`, `.github/` |
| Home Assistant consumer guide and reference consumer | The Home System change itself is the owner's | — |
| Deployment and the seven-day run | Owner task | — |

## M2 to M4

As RFC section 9. Each is broken into issues at the end of the milestone before it.

- **M2 Screened synthesis.** Begins with the selection-criteria ADR, before the evaluation set is scored.
- **M3 Feedback and replacement.**
- **M4 Next capability**, chosen from the deferred list by an ADR.

## Commercial track

Runs in parallel from the acceptance of the RFC (issue 0.5). Its documents are in [`docs/providers/`](../providers/). It has no exit criterion of its own; its findings are reviewed at the end of M3.
