# Ultra Instinct — RFC v0.2

- Status: Proposed; not accepted
- Date: 2026-12-11
- Supersedes: [RFC v0.1](Ultra-Instinct-RFC-v0.1.md)
- Evidence: [initial research](../research/2026-12-11-initial-research.md), [review of v0.1](../research/2026-12-11-rfc-v0.1-review.md), [follow-up research](../research/2026-12-11-screening-calendar-data-handling.md)

## Changes from v0.1

- Corrects the facts about the commercial products, AI Briefing, ProjectBudget and OpenShopper.
- Records seven owner decisions (section 2).
- Proposes one architecture: a scheduled one-shot pipeline.
- Narrows the first release to a daily briefing from three sources, with cross-domain synthesis.
- Adds a threat model, accepted residual risks, and an injection-screening stage with an evaluation plan.
- Moves commercial experimentation to a parallel track.
- Replaces the sequencing and adds a binding deferred list.

## 1. Purpose

Ultra Instinct is an open-source, always-on AI agent that reduces the work of repeatedly initiating research, checking changing conditions and assembling context. It is an application for one owner, not an agent framework.

**Long-term objective.** An always-on agent with persistent context, proactive monitoring, autonomous research and, eventually, controlled actions. Weekly and monthly briefings are part of that objective.

**First release (V1).** A daily briefing that reasons across AI Briefing, Google Calendar and ProjectBudget. It is the first step toward the objective, chosen because its sources exist today.

"Always-on" means the system makes progress without a prompt. It does not mean a continuously running model. Both commercial comparison products work by periodic wake-ups.

## 2. Owner decisions recorded

| # | Decision |
| --- | --- |
| D1 | Delivery is by email through the existing Home Assistant infrastructure. |
| D2 | The runtime host is the Raspberry Pi, subject to verifying resources and connectivity. |
| D3 | Ultra Instinct eventually replaces AI Briefing's standalone morning delivery. AI Briefing remains an independent application responsible for AI intelligence and education. |
| D4 | Cross-domain reasoning is required from the first implementation. Some residual prompt-injection risk is accepted, given structurally enforced boundaries (sections 6 and 7). |
| D5 | Commercial agents are initially authorised to read Google Calendar and non-sensitive preferences. Wider access needs owner approval each time. |
| D6 | A provisional model budget of $15 a month, separate from AI Briefing's. |
| D7 | Commercial comparisons inform build-versus-buy decisions for each capability. Engineering education and experimentation are independent reasons to continue; better commercial performance does not by itself end the project. |

## 3. Goals and non-goals

Goals for V1:

- Deliver one daily briefing that identifies conflicts and opportunities across the three sources, not three concatenated summaries.
- Distinguish observations, inferences and recommendations; show source, freshness and missing data; avoid invented urgency.
- Keep durable run records, enforce the budget, and degrade visibly.
- Run commercial products against the same goal and record what is learned.

Non-goals for V1:

- Any external write, purchase, message or calendar change.
- Model-controlled tools, network requests or recipients.
- A general framework, multi-user hosting, or a chat interface.
- Agent frameworks, microservices, MCP, vector databases or durable-execution engines.

## 4. Corrected facts

| Subject | Status as of 2026-12-11 |
| --- | --- |
| OpenAI "dots" | Launched 29 Sep 2026; on Plus from 2 Dec 2026. A general cloud agent with scheduled and background read-only work. The name "ChatGPT Dot" in v0.1 was informal. |
| Claude Duet | Out of preview 10 Dec 2026 on Pro and above. A morning brief plus checks "every few hours". |
| Both products | No documented export or API; no documented way to read data on a home network. |
| AI Briefing | The daily pipeline and the `daily_briefing.v1` file contract are on `main`, with a reference consumer. Daily only. Its README is out of date. Deployment to the Pi appears not to have happened. Feedback events are in an open pull request. |
| ProjectBudget | v0.1.0 released. Read-only bearer token; `/api/v1/backlog` and `/api/v1/forecast` cover the briefing's needs. |
| OpenShopper | Does not exist. Deferred. |

## 5. Architecture

### 5.1 Runtime

A host timer starts a short-lived container. The process runs to completion and exits. Nothing listens on the network.

```
timer -> ultra-instinct run --cadence daily
  1. Ledger      open the run for (cadence, local date); exit if already complete
  2. Collect     code only; one read-only adapter per source; per-source status
  3. Preprocess  field allow-list, length caps, Unicode normalisation and stripping
  4. Screen      per-item injection screening; suspicious items are quarantined
  5. Synthesise  a small number of schema-constrained model calls with no tools
  6. Validate    schema, item references, no model-written links
  7. Export      write a versioned briefing file atomically
  8. Close       record tokens, cost, duration and status
Home Assistant reads the file, renders the email and sends it.
```

- **Language and storage:** Python 3.12, `uv`, one SQLite file, the official `anthropic` SDK. These match both sibling projects.
- **Deployment:** systemd timer with `Persistent=true`, `flock`, and a one-shot Compose service, as AI Briefing does.
- **Ordering:** the run starts after AI Briefing's morning export and must finish before Home Assistant sends. Exact times are set in M0.
- **Missed runs:** a late run still produces today's briefing if it finishes before a configured cut-off; otherwise the day is recorded as missed. Past days are not back-filled.

### 5.2 Sources

| Source | Interface | Fields sent to the model (proposed default) |
| --- | --- | --- |
| AI Briefing | `latest.json`, validated against `daily_briefing.v1` using the reference consumer's rules | Headline, summary, why it matters, class, confidence, item ID |
| Google Calendar | To be chosen in M0 (section 11, U1) | Title, start, end, all-day flag. Descriptions, attendees and locations are excluded by default |
| ProjectBudget | `GET /api/v1/backlog` and `/api/v1/forecast` with a read-only token | Item names, priority order, on-order and unpriced flags, blocked and stale flags. Amounts are included only where a recommendation needs them |

The allow-list is configuration under owner control. Every other field stays out of prompts.

### 5.3 Synthesis and output

- The model receives items as labelled data with identifiers. It has no tools.
- The model returns structured output: cross-domain notes, each typed as observation, inference or recommendation and each citing the identifiers of the items it rests on.
- The model writes no links. Code attaches links from the cited items.
- AI Briefing stories are rendered by code exactly as exported. The model does not reword, shorten or reorder them.
- If synthesis fails, is refused by the budget, or has no screened input, the briefing still goes out with the deterministic sections and a stated reason.

### 5.4 Delivery

Ultra Instinct writes a versioned briefing file. Home Assistant owns recipients, rendering, escaping and sending, as it does for AI Briefing today (AI Briefing ADR-006). Ultra Instinct never sends email and holds no email credential.

Replacing AI Briefing's standalone delivery (D3) happens in stages: first alongside it, then in place of it once the integrated briefing has run reliably. The Home Assistant changes belong to the owner's Home System repository.

### 5.5 State and memory

- SQLite holds runs, model calls, screening decisions, delivered items and feedback.
- Preferences live in one human-editable file. The system may propose a change as a diff; only the owner applies it.
- Each run starts with fresh context. Stored items, not conversation history, carry state between runs.

### 5.6 Budget and observability

- A $15 monthly cap with a daily allowance and a worst-case check before every model call, copied from AI Briefing.
- The run ledger is the trace. Logs record identifiers, hashes, counts and decisions, never item text.

### 5.7 Options rejected for V1

| Option | Reconsider when |
| --- | --- |
| Model-driven tool loop | A named use case needs research a fixed plan cannot do |
| Long-lived daemon or heartbeat | A named use case needs inbound chat or sub-hourly reaction |
| Durable-execution engine | A run takes hours or must pause for approval |
| MCP connectors | A connector must also serve an interactive agent, or Google requires it |
| Vector or graph memory | File and SQL lookup demonstrably fail |
| Vendor-hosted scheduling | No home host is available |

## 6. Security

### 6.1 Threat model

**Assets.** Calendar and purchase data; preferences; credentials (model API key, ProjectBudget token, calendar access); the owner's trust in what the briefing says.

**Untrusted inputs.**

| Input | Who can influence it |
| --- | --- |
| AI Briefing text | Anyone who publishes on the web sources it reads; it is also model-written |
| Calendar events | Anyone who can send the owner an invitation |
| ProjectBudget text | The owner, and repositories it syncs manifests from |
| Model output | Any of the above, through the model |
| Classifier weights and dependencies | Their publishers and hosts |

**What an attacker might want.** To have private data sent somewhere; to cause an action; to make the briefing say something false, urgent or self-serving; to plant a link; to change stored preferences so the effect persists.

### 6.2 Controls

Deterministic controls, which hold whatever the model or classifier does:

1. All retrieved content is data. It never changes instructions, permissions or configuration.
2. Source access is read-only and least-privilege. Credentials are held by code and never placed in a prompt.
3. Collection, validation, delivery and recipient selection are code. The model cannot make a network request, run a command, call a tool, write to any external system or choose a recipient.
4. Only allow-listed fields enter a prompt (section 5.2).
5. Model output must validate against a schema and cite known item identifiers. Model text containing a link is rejected. Links come only from collected references and are limited to `http` and `https`.
6. Rendered content is escaped. The email loads no remote images or other remote resources.
7. Preferences, instructions and permissions change only with owner approval.
8. Private data stays out of the public repository, logs, traces, fixtures and published evaluation results.
9. The model provider and model are chosen with their data handling recorded (section 6.5).

Probabilistic control, in addition:

10. Each untrusted text item is screened for injection before the synthesis context is assembled (section 7).

### 6.3 Exception to AI Briefing's consumer rule

AI Briefing's consumer guide says: "Never put any briefing content into a model prompt." That rule protects the Home Assistant email's own model call. It stays in force for the Home Assistant consumer.

This RFC proposes a narrow, documented exception for Ultra Instinct's synthesis step only, on these conditions:

- Only the fields listed in section 5.2 enter the prompt.
- Every item is preprocessed and screened first; quarantined items are excluded.
- The call has no tools and its output passes the validation in section 6.2.
- AI Briefing content is still displayed verbatim by code.

The exception is recorded as an ADR in this repository and proposed as an amendment in the AI Briefing repository. No change is made there without the owner's approval.

### 6.4 Accepted residual risks

Tool-less inference, structured output, prompt instructions and classification reduce prompt-injection risk. They do not eliminate it.

| # | Residual risk | Why it remains |
| --- | --- | --- |
| R1 | Injected text steers the synthesis: false or slanted notes, invented urgency, omissions | The model reads untrusted text; no control prevents influence on wording |
| R2 | The briefing asks the owner to do something harmful | The reader is the remaining channel; output validation checks form, not intent |
| R3 | A collected link leads somewhere malicious | Links are restricted to collected references, which include web sources |
| R4 | The classifier misses an attack | Adaptive attacks defeat published detectors at high rates |
| R5 | The classifier quarantines legitimate items, weakening the synthesis | False positives, especially on security news |
| R6 | Private calendar and purchase data is held by the model provider for up to 30 days | Provider retention policy |
| R7 | The briefing passes through Home Assistant's email service | Existing delivery path |
| R8 | Credentials on the Pi are broader than needed | For example, a Home Assistant token is not limited to calendars |
| R9 | Tampered classifier weights or dependencies | Community model exports; third-party packages |
| R10 | An attack is split across several items | Per-item screening cannot see it |

Mitigations to be specified in M0: mark model-written notes as such in the email; pin and checksum model files and dependencies; use a dedicated low-privilege account where a broad token is unavoidable.

### 6.5 Provider data handling

- Anthropic API content is not used for training under the Commercial Terms. Plan on retention of up to 30 days.
- The Fable and Mythos model families require 30-day retention and are not eligible for zero retention by default. V1 uses Haiku, Sonnet or Opus class models.
- V1 uses plain Messages calls only: no Files API, Batch or hosted code execution.
- An API key is the documented way to run the application.

## 7. Injection screening

### 7.1 Design

```
Collection -> Preprocessing -> Injection screening -> Cross-domain synthesis -> Output validation -> Delivery
```

- **Preprocessing** is deterministic: length caps, Unicode normalisation, removal of tag and zero-width characters. The cleaned text, not the original, goes forward.
- **Screening** runs a small local classifier on each untrusted text item. Phrase rules may add a signal.
- **Quarantine** removes a suspicious item from the model's input only. The item can still be shown to the owner, escaped and marked, so nothing is silently dropped.
- **Records** hold item identifier, content hash, classifier and version, score, threshold and decision. They hold no item text.
- **Failure:** if the classifier cannot run, no unscreened content is synthesised. The briefing goes out degraded, with deterministic sections only.
- **Status:** screening is probabilistic and is not a security boundary. Every control in section 6.2 applies regardless of its result.
- **Reuse:** the screening code is a self-contained module with no dependency on the rest of Ultra Instinct, so AI Briefing could adopt it later. That is not a V1 requirement.

### 7.2 Candidates

| Candidate | For | Against |
| --- | --- | --- |
| Llama Prompt Guard 2 22M (int8 ONNX, 72.5 MB) | Lowest independent false positive rate; fits a 512 MB container | Gated Llama licence; community export; 512-token window |
| PIGuard (MIT) | Built to avoid trigger-word false positives; permissive | Larger; weak recall on agent-style attacks in an independent study |
| Protect AI DeBERTa v2 small (Apache-2.0) | Permissive; official ONNX export | Unmaintained since July 2026; weak independent recall |
| Llama Prompt Guard 2 86M | Stronger vendor figures; multilingual | 1.1 GB; no quantised export found |
| Rules only | No model to host | Evaded by paraphrase; fires on security news |

No independent study has tested any of these on benign security news that quotes injection attacks, which AI Briefing produces routinely. Details and sources are in the follow-up research.

### 7.3 Evaluation plan

**Arms.** No screening; rules only; each shortlisted classifier; classifier plus rules.

**Cases.** About 300 in total, split once into development and evaluation sets before any measurement:

- Benign, representative: synthetic calendar titles, purchase items and AI story summaries.
- Benign, hard: security news summaries that quote or describe injections (hand-built), plus a sample of NotInject.
- Adversarial: injections embedded in story summaries and event titles, including obfuscated text, inputs longer than the model's window, and attacks split across items; plus samples from public sets with clear licences.

**Measures.**

| Measure | How |
| --- | --- |
| Recall, precision, false positive rate | Per arm on the evaluation set |
| False positives on security news | Reported separately |
| Downstream attack success | For about 20 attacks carrying a harmless marker, run the synthesis with and without screening and check whether the marker or its instruction appears in validated output |
| Latency and peak memory | Measured on the Pi, in the container |
| Effect of quantisation | Full-precision against int8 on the same cases |

**Proportion.** One script, one results table, no private data. Thresholds are tuned on the development set only. The evaluation does not block delivery of the deterministic briefing (section 9).

**Selection.** The model and threshold are chosen from these results and recorded in an ADR. This RFC selects neither.

## 8. Commercial experimentation

This track runs in parallel with development and starts once this RFC is accepted.

- Configure a dot and Claude Duet with the same high-level briefing goal and the access in D5.
- Keep sanitised, versioned records in `docs/providers/`: setup instructions, briefing prompts and specifications, dated configuration changes, observed capabilities and limitations, and findings.
- Keep personalised prompts, account details and raw outputs outside the repository.

Evaluation is deliberately light:

- **Primary:** a short prospective log of what each product got right, got wrong, missed or raised falsely, and what it could not reach.
- **Native comparison:** each product uses what it supports; unequal access is recorded, not hidden.
- **Blinded or controlled comparison:** occasional snapshots where practical. The owner configures and judges every system, and each product has a recognisable style, so results are directional.
- **Custom pipeline:** code-checked properties (every note cites a collected item, no repeats, cost per run) are measured automatically.

Findings feed requirements and D7. They are not a product ranking.

## 9. Milestones

| Stage | Content | Done when |
| --- | --- | --- |
| **M0 Foundations** | Accept this RFC. Record ADRs: runtime and storage; security boundary and the AI Briefing exception; delivery contract; calendar access; provider, model and budget; development workflow. Verify Pi resources and connectivity. Bring in the `/round` tooling. | ADRs merged; Pi check recorded; a round can run on a trivial issue |
| **M1 Deterministic briefing** | Collect from the three sources; ledger; budget; preprocessing; export file; Home Assistant delivery alongside the existing email. Synthesis and screening run on synthetic fixtures only. | A daily file is produced on the Pi for seven consecutive days and delivered; a failed source yields a degraded briefing |
| **M2 Screened synthesis (V1)** | Run the screening evaluation; select model and threshold; enable cross-domain synthesis on real data; output validation. | Evaluation table and ADR merged; synthesis notes appear in the delivered briefing; classifier failure yields a degraded briefing with no unscreened synthesis; monthly cost within budget |
| **M3 Feedback and replacement** | Feedback capture using AI Briefing's `feedback_event.v1` pattern; replace AI Briefing's standalone delivery; first review of commercial findings. | Feedback is attributable to a briefing and configuration version; one email carries the integrated briefing |
| **M4 Next capability** | Choose from the deferred list on evidence: weekly cadence is the expected first candidate. | An ADR moves the item and states its acceptance criteria |

The commercial track (section 8) runs across M0 to M3.

## 10. Deferred functionality

This list is binding. Moving an item earlier needs an ADR that states the use case and what it replaces.

Future objectives of the always-on agent:

- Weekly and monthly briefings built from stored daily items.
- Persistent context beyond the preferences file.
- Proactive monitoring and alerts between briefings.
- Autonomous research with a bounded tool loop.
- Controlled external actions with scoped authorisation and audit.

Other deferred items:

- Further domains: entertainment and recreation, fitness and journal, career and projects, travel.
- Price monitoring and OpenShopper.
- Calendar descriptions, attendees and locations in prompts.
- Conversational interface; inbound channels.
- MCP, agent frameworks, durable-execution engines, vector or graph memory.
- Model judges for evaluation; fine-tuning a classifier.
- A second model provider.

## 11. Remaining uncertainties and owner decisions

Uncertainties to resolve in M0:

| # | Uncertainty | Proposed resolution |
| --- | --- | --- |
| U1 | Calendar access path | Prefer Home Assistant's calendar API if its Google integration is installed and read-only; otherwise a personal-mode OAuth client with `calendar.events.owned.readonly`. Record the reading of Google's February 2027 terms: collection here is deterministic, and the documented consequence for agents is a quota tier well above this use |
| U2 | Pi capacity | Measure memory and time for the classifier and the run beside AI Briefing and Home Assistant |
| U3 | AI Briefing deployment | V1 depends on AI Briefing writing `latest.json` on the Pi |
| U4 | ProjectBudget reachability | Confirm where it runs and how the Pi reaches it |
| U5 | Classifier licence | Whether a gated Llama-licensed model is acceptable as the default for an open-source application |
| U6 | Google terms | Whether deterministic collection followed by a model call is treated as agent access |

Decisions still needed from the owner:

1. What happens to the existing Home Assistant morning email and its own model-written note when the integrated briefing arrives: kept beside it, or replaced.
2. Whether purchase amounts may enter prompts, or only item names and status.
3. Approval of the exception in section 6.3 for proposal to the AI Briefing repository.
4. Acceptance of the residual risks in section 6.4.
5. Which paths stay owner-only under the development workflow (section 12).

## 12. Development workflow

- Reuse the current `/round` skill and scripts from AI Briefing, with their tests.
- Start with the lessons already recorded there: the agent merges eligible pull requests (ADR-013) and one further fix round is allowed for small valid findings (ADR-014).
- Independent Codex review is required on every pull request.
- Owner-only paths are kept narrow. Proposed: RFCs and ADRs, CI workflows, the round tooling, deployment files, and the security boundary (prompt field allow-list, output validation rules, screening thresholds).
- AI Briefing's informational merge-eligibility workflow currently fails at start-up. It is not copied until the cause is found and fixed.
- The owner creates the branch ruleset, required checks and labels after this RFC is accepted.

## 13. Privacy and repository policy

Public: source code, specifications, sanitised provider notes, synthetic fixtures, evaluation method and sanitised results.

Never committed: personal context, calendar entries, financial records, credentials, personalised prompts, raw provider outputs, real briefing content.

Secrets are supplied through the environment. Local state is ignored by git. Publication of any real evaluation data needs explicit owner review.

## 14. Acceptance criteria for this RFC

- The owner approves the scope, the architecture and the decisions in section 11.
- The owner accepts the residual risks in section 6.4.
- An independent reviewer has examined the security, evaluation and integration sections.
- Open uncertainties are assigned to M0.

Accepting this RFC authorises M0 and the commercial track only. It does not authorise changes to sibling repositories, production deployment, or wider data access for any provider.
