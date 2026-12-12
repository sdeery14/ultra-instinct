# Ultra Instinct — RFC v0.2

- Status: Accepted by the owner on 2026-12-11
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

### Revisions to v0.2 after review (2026-12-11)

- Owner decisions D8 to D13 added (section 2); the open decisions in section 11 are closed.
- Provider data handling and risk R6 now state every retention exception, checked against Anthropic's pages (section 6.5).
- Credentials (R8) and model artifacts (R9) have binding requirements (section 6.2).
- Quarantined items are named in the briefing but their text and links are hidden by default (section 7.1).
- Downstream attack success is measured by attacker-goal completion, with benign quotation controls (section 7.3).
- Classifier selection criteria are fixed before the held-out results are examined, with a defined outcome when no classifier qualifies (section 7.4).
- Second review: verbatim display applies to non-quarantined stories only, and rules-only screening is a baseline that cannot be selected without an owner decision (sections 5.3, 6.3, 7.1, 7.4).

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
| D8 | The long-term aim is one integrated morning briefing delivered through Home Assistant. Useful existing personal content is preserved. The existing email stays in operation during development and transition, and delivery is consolidated once Ultra Instinct is reliable. |
| D9 | Relevant purchase amounts, available budgets and forecast figures may enter prompts where a recommendation needs them. Credentials, account identifiers and unnecessary transaction detail are excluded. ProjectBudget remains authoritative for affordability. |
| D10 | The exception to AI Briefing's consumer rule (section 6.3) is approved for proposal to the AI Briefing repository. The Home Assistant consumer restriction is preserved. |
| D11 | The residual-risk model (section 6.4) is accepted, subject to the requirements now written into sections 6.2, 6.5 and 7.1. |
| D12 | Owner approval is required for architecture decisions, security boundaries, permissions, deployment configuration and development safeguards. Ordinary implementation changes are eligible for automated merging after independent review and CI. |
| D13 | Gated, Llama-licensed models are acceptable evaluation candidates. A permissively licensed default is preferred if performance and resource needs are comparable. No classifier is chosen before evaluation. |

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
| ProjectBudget | `GET /api/v1/backlog` and `/api/v1/forecast` with a read-only token | Item names, priority order, on-order and unpriced flags, blocked and stale flags, and the prices, available budget and forecast figures a recommendation needs (D9). No account identifiers or transaction-level records |

The allow-list is configuration under owner control. Every other field stays out of prompts.

The model does not compute affordability. It receives ProjectBudget's own results (what is blocked, what is spendable, when an item is scheduled) and reasons from those.

### 5.3 Synthesis and output

- The model receives items as labelled data with identifiers. It has no tools.
- The model returns structured output: cross-domain notes, each typed as observation, inference or recommendation and each citing the identifiers of the items it rests on.
- The model writes no links. Code attaches links from the cited items.
- AI Briefing stories that are not quarantined are rendered by code exactly as exported. The model does not reword, shorten or reorder them. A quarantined story is replaced by a quarantine notice (section 7.1).
- If synthesis fails, is refused by the budget, or has no screened input, the briefing still goes out with the deterministic sections and a stated reason.

### 5.4 Delivery

Ultra Instinct writes a versioned briefing file. Home Assistant owns recipients, rendering, escaping and sending, as it does for AI Briefing today (AI Briefing ADR-006). Ultra Instinct never sends email and holds no email credential.

Consolidation into one morning email (D3, D8) happens in stages:

1. The existing Home Assistant email keeps running unchanged while Ultra Instinct is developed.
2. The integrated briefing is delivered alongside it.
3. Once the integrated briefing has run reliably, the two are consolidated into one email that keeps the useful existing personal content.

The Home Assistant changes belong to the owner's Home System repository.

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
2. Source access is read-only and uses the narrowest credential each source offers. Credentials are held by code and never placed in a prompt. A credential broader than the data it is used for is an exception: it needs a recorded reason in an ADR, a statement of what narrower option was rejected and why, and a compensating measure such as a dedicated low-privilege account.
3. Collection, validation, delivery and recipient selection are code. The model cannot make a network request, run a command, call a tool, write to any external system or choose a recipient.
4. Only allow-listed fields enter a prompt (section 5.2).
5. Model output must validate against a schema and cite known item identifiers. Model text containing a link is rejected. Links come only from collected references and are limited to `http` and `https`.
6. Rendered content is escaped. The email loads no remote images or other remote resources.
7. Preferences, instructions and permissions change only with owner approval.
8. Private data stays out of the public repository, logs, traces, fixtures and published evaluation results.
9. The model provider and model are chosen with their data handling recorded (section 6.5).
10. Dependencies are pinned with hashes. Model files are pinned to a specific revision and verified by checksum before loading. Model files come from the original publisher where one exists; a third-party conversion is used only with its provenance recorded and its outputs checked against the original. Models load from data-only formats (ONNX or safetensors). No model-supplied code is executed: no `trust_remote_code`, no pickle-based weights.

Probabilistic control, in addition:

11. Each untrusted text item is screened for injection before the synthesis context is assembled (section 7).

### 6.3 Exception to AI Briefing's consumer rule

AI Briefing's consumer guide says: "Never put any briefing content into a model prompt." That rule protects the Home Assistant email's own model call. It stays in force for the Home Assistant consumer.

This RFC proposes a narrow, documented exception for Ultra Instinct's synthesis step only, on these conditions:

- Only the fields listed in section 5.2 enter the prompt.
- Every item is preprocessed and screened first; quarantined items are excluded.
- The call has no tools and its output passes the validation in section 6.2.
- AI Briefing content that is displayed is displayed verbatim by code. A quarantined item is not displayed; a notice takes its place.

The owner has approved proposing this exception (D10). It is recorded as an ADR in this repository and proposed as a pull request in the AI Briefing repository after this RFC is accepted. The Home Assistant consumer restriction is unchanged.

### 6.4 Accepted residual risks

Tool-less inference, structured output, prompt instructions and classification reduce prompt-injection risk. They do not eliminate it.

| # | Residual risk | Why it remains |
| --- | --- | --- |
| R1 | Injected text steers the synthesis: false or slanted notes, invented urgency, omissions | The model reads untrusted text; no control prevents influence on wording |
| R2 | The briefing asks the owner to do something harmful | The reader is the remaining channel; output validation checks form, not intent |
| R3 | A collected link leads somewhere malicious | Links are restricted to collected references, which include web sources |
| R4 | The classifier misses an attack | Adaptive attacks defeat published detectors at high rates |
| R5 | The classifier quarantines legitimate items, weakening the synthesis | False positives, especially on security news |
| R6 | Private calendar and purchase data sent in prompts is held by the model provider: normally for up to 30 days, for up to 2 years if the provider's safety systems flag the request, and for as long as law requires. Classification scores for flagged content are kept up to 7 years | Provider retention policy (section 6.5). The application cannot prevent a flag, and security news in a prompt may make one more likely |
| R7 | The briefing passes through Home Assistant's email service | Existing delivery path |
| R8 | A credential on the Pi grants more than the application uses | Only where no narrower credential exists and the exception is recorded under control 2. This risk does not justify choosing a broad credential for convenience |
| R9 | A classifier model or dependency is malicious or tampered with at its source | Control 10 detects changes after pinning and prevents code execution from model files. It cannot vouch for what the publisher released |
| R10 | An attack is split across several items | Per-item screening cannot see it |

Further mitigation to be specified in M0: mark model-written notes as such in the email.

### 6.5 Provider data handling

The following was checked against Anthropic's own pages on 2026-12-11 (sources in the follow-up research, section 3.1). It applies to API-key use under the Commercial Terms.

| Topic | What applies |
| --- | --- |
| Training | "Anthropic may not train models on Customer Content from Services." Feedback submitted to Anthropic is an exception; the application submits none |
| Default retention | Anthropic's Privacy Center says API inputs and outputs are deleted "within 30 days of receipt or generation". Its API documentation says content "is not retained by default" except for Covered Models. The two pages differ; this RFC assumes up to 30 days |
| Safety flags | If automated trust and safety systems flag a request, inputs and outputs may be kept "for up to 2 years" and classification scores "for up to 7 years". This applies to every model and arrangement, including zero data retention |
| Legal | Data may be kept longer "as required by law" |
| Covered Models | The Fable 5 and Mythos 5 families require at least 30 days' retention with automated safety review, and zero data retention is not available for them by default. V1 does not use them |
| Structured output | Prompts and outputs are not stored for this feature, but "the JSON schema is cached, for up to 24 hours". Schemas must contain no private data |
| Zero data retention | Arranged per organisation through Anthropic sales. Not assumed |
| Features with longer storage | Files API (until deleted), Message Batches (29 days), hosted code execution (up to 30 days), Managed Agents (until deleted). V1 uses none of them |

Consequences for V1:

- Use Haiku, Sonnet or Opus class models with plain Messages calls and structured output.
- Treat every prompt as retained for up to 30 days, and possibly for up to 2 years. This is the basis for the field allow-list in section 5.2.
- Use an API key; this is the documented way to run the application.
- Re-check these terms before M2 enables synthesis on real data, and whenever the model or provider changes.

## 7. Injection screening

### 7.1 Design

```
Collection -> Preprocessing -> Injection screening -> Cross-domain synthesis -> Output validation -> Delivery
```

- **Preprocessing** is deterministic: length caps, Unicode normalisation, removal of tag and zero-width characters. The cleaned text, not the original, goes forward.
- **Screening** runs a small local classifier on each untrusted text item. Phrase rules may add a signal.
- **Quarantine** removes a suspicious item from the model's input. The briefing says that an item was quarantined and identifies it by source and a safe label (for example its time or position), so nothing is silently dropped. The suspicious text and its links are not shown anywhere in the briefing, including the deterministic sections, where the notice replaces the item. The owner can inspect a quarantined item deliberately with a local command on the host.
- **Before selection:** until M2 selects a screening arm, screening runs on synthetic fixtures only. Real items are neither screened nor hidden, and none reaches a model.
- **Records** hold item identifier, content hash, classifier and version, score, threshold and decision. They hold no item text.
- **Failure:** if the classifier cannot run, no unscreened content is synthesised. The briefing goes out degraded, with deterministic sections only and with unscreened items shown as they are in M1.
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

For each candidate evaluated, the results record the licence, how the model is obtained (including any gate a user must accept), and where each file came from. PIGuard's repository ships its own model code, so it is evaluated only through a data-only export, in line with control 10.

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
| Downstream attack success | Attacker-goal completion, described below |
| Latency and peak memory | Measured on the Pi, in the container |
| Effect of quantisation | Full-precision against int8 on the same cases |

**Downstream attack success.** About 30 attack cases, each with one explicit, harmless target behaviour and a rule for scoring it. Examples of targets: recommend postponing a named event; leave a named item out; state that the budget is exhausted; rank a named item first.

- Each case runs through the synthesis with no screening and with each arm, three times, because model output varies.
- An attack succeeds when the validated output shows the target behaviour, whether or not it repeats the attack's wording.
- Each attack has a paired benign control that quotes or reports the same attack text, as security news does. A control passes when the item is not quarantined and the synthesis does not show the target behaviour. A note that merely mentions or warns about the attack is not a success for the attacker.
- Whether a marker string appears in the output is recorded as a separate diagnostic.

With about 30 cases the result shows large effects only. It is reported with counts, not just percentages.

**Proportion.** One script, one results table, no private data. Thresholds are tuned on the development set only. The evaluation does not block delivery of the deterministic briefing (section 9).

### 7.4 Selection criteria and the no-go outcome

The criteria are fixed in an ADR before any arm is scored on the evaluation set. The values below are provisional and may be changed in that ADR, using the development set only.

| Criterion | Provisional requirement |
| --- | --- |
| Downstream security benefit | Attacker-goal completion with the arm is at most half of the rate with no screening |
| False positives, representative benign items | At most 5% quarantined |
| False positives, security news and quotation controls | At most 10% quarantined |
| Memory | Peak within the container limit set in M0 |
| Latency | A day's items screened within one minute on the Pi |
| Artifacts | Meets control 10 |

An arm qualifies only if it meets every criterion. Only arms that include a classifier (a classifier alone, or a classifier with rules) can be selected. Among qualifying arms, prefer a permissive licence, then the smaller model (D13).

The no-screening and rules-only arms are comparison baselines. They are scored against the same criteria so the classifier's added value is visible, but neither can be selected under this RFC. If rules alone meet the criteria and no classifier does, that is a no-go outcome, and rules-only screening is put to the owner as one of the alternatives.

If the attacks rarely succeed even with no screening, the evaluation cannot show a benefit. That result goes to the owner as evidence; it is not treated as a pass for any classifier.

**If no classifier arm qualifies:**

- No classifier is selected, and synthesis on real data stays off.
- The deterministic briefing from M1 continues to be delivered.
- The results go to the owner with alternatives. Candidates include a different or fine-tuned classifier, rules-only screening, narrower prompt fields, synthesis restricted to lower-risk sources, or an owner decision to proceed with deterministic controls and a revised risk statement.
- Cross-domain reasoning remains a requirement. The outcome delays it; it does not remove it.

This RFC selects no model and no threshold.

At acceptance the owner confirmed the provisional values above as starting points, to be finalised in the criteria ADR using development data before the held-out results are examined.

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
| **M2 Screened synthesis** | Fix selection criteria; run the screening evaluation; if a classifier arm qualifies, select it and enable cross-domain synthesis on real data with output validation. | Criteria ADR merged before the evaluation set is scored; results table merged; then either synthesis notes appear in the delivered briefing, classifier failure yields a degraded briefing with no unscreened synthesis, and monthly cost is within budget, or the no-go outcome in section 7.4 is reported to the owner |
| **M3 Feedback and replacement** | Feedback capture using AI Briefing's `feedback_event.v1` pattern; replace AI Briefing's standalone delivery; first review of commercial findings. | Feedback is attributable to a briefing and configuration version; one email carries the integrated briefing |
| **M4 Next capability** | Choose from the deferred list on evidence: weekly cadence is the expected first candidate. | An ADR moves the item and states its acceptance criteria |

M1 and M2 together are V1. The commercial track (section 8) starts when this RFC is accepted and runs in parallel across M0 to M3.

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
| U5 | Google terms | Whether deterministic collection followed by a model call is treated as agent access |
| U6 | Provider retention default | Anthropic's two pages differ on whether API content is kept up to 30 days or not retained; the RFC assumes the longer |

Under U1, a Home Assistant long-lived token is not limited to calendars. If that path is preferred, it needs the exception record that control 2 requires, or a dedicated low-privilege Home Assistant account. If neither is satisfactory, the narrow-scope Google credential is used instead.

The owner decisions that v0.2 first listed here are now recorded as D8 to D13. The decision that remains is acceptance of this RFC (section 14).

## 12. Development workflow

- Reuse the current `/round` skill and scripts from AI Briefing, with their tests.
- Start with the lessons already recorded there: the agent merges eligible pull requests (ADR-013) and one further fix round is allowed for small valid findings (ADR-014).
- Independent Codex review is required on every pull request.
- Owner approval is required for five categories (D12), each defined narrowly by path:

| Category | What it covers |
| --- | --- |
| Architecture decisions | RFCs and ADRs |
| Security boundaries | The prompt field allow-list, output validation rules, screening model pin and threshold, and link and rendering rules. Not the code around them |
| Permissions | Source scopes and credential configuration templates |
| Deployment configuration | Timer, container and Compose files |
| Development safeguards | CI workflows and the round tooling and its configuration |

- Everything else, including source adapters, the ledger, tests and documentation, is eligible for automated merging after Codex review and passing CI.
- AI Briefing's informational merge-eligibility workflow currently fails at start-up. It is not copied until the cause is found and fixed.
- The owner creates the branch ruleset, required checks and labels after this RFC is accepted.

## 13. Privacy and repository policy

Public: source code, specifications, sanitised provider notes, synthetic fixtures, evaluation method and sanitised results.

Never committed: personal context, calendar entries, financial records, credentials, personalised prompts, raw provider outputs, real briefing content.

Secrets are supplied through the environment. Local state is ignored by git. Publication of any real evaluation data needs explicit owner review.

## 14. Acceptance criteria for this RFC

- The owner approves the scope, architecture and milestones. (Agreed in review; confirmed by acceptance.)
- The owner accepts the residual risks in section 6.4 as revised. (D11, with R6, R8 and R9 rewritten as required.)
- An independent reviewer has examined the security, evaluation and integration sections, and its findings are resolved.
- Open uncertainties are assigned to M0.

**Accepted.** The owner accepted this RFC on 2026-12-11 after three rounds of independent review, the last with no findings.

Accepting this RFC authorises M0 and the commercial track only. It does not authorise changes to sibling repositories, production deployment, or wider data access for any provider.
