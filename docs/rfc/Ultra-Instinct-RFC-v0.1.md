# Ultra Instinct — RFC v0.1

- Status: Superseded by [RFC v0.2](Ultra-Instinct-RFC-v0.2.md); kept for history
- Date: 2026-12-11
- Scope: Product definition, research questions and evaluation design

## 1. Motivation

AI can amplify individual capabilities, but prompt-driven interaction requires the human to repeatedly initiate research, check changing conditions and assemble context. Ultra Instinct is an open-source always-on AI agent intended to reduce that burden through proactive, evidence-backed assistance. It is an application, not a general-purpose agent framework.

The initial use case is integrated daily, weekly and monthly briefings. These are a means of testing continuous intelligence, not the permanent boundary of the product. ChatGPT Dot and Claude Duet are commercial comparison implementations, not dependencies of Ultra Instinct.

## 2. Goals and non-goals

Goals:
- Maintain awareness of relevant external developments and authorized user context between interactions.
- Synthesize information across domains into concise, actionable, evidence-backed recommendations.
- Support persistent objectives, preferences and feedback, while making the provenance and freshness of context visible.
- Integrate independently useful existing applications without absorbing their code.
- Evaluate custom and commercial implementations against a common task contract; publish reproducible methodology and sanitized results.

Non-goals for the first release:
- General-purpose agent framework, multi-tenant hosting or a marketplace.
- Autonomous purchases, messages, calendar modifications or other consequential external actions.
- Replicating existing specialized applications or committing to a particular agent framework, model provider, deployment topology or database before review.
- Continuous model inference merely to satisfy the phrase "always-on."

## 3. Product behavior

Always-on means the system can make progress without an interactive prompt, using scheduled or event-driven work as justified. It does not imply a continuously running LLM.

| Cadence | Purpose | Initial expected content |
| --- | --- | --- |
| Daily | Execute today | Relevant AI developments and learning, calendar, immediate obligations, planned training, time-sensitive developments, next actions |
| Weekly | Plan ahead | Industry developments, upcoming commitments, entertainment and outdoor opportunities, training progress, project and purchase priorities |
| Monthly | Review and adjust | Longer-term trends, goals, learning and project progress, upcoming trips and purchasing roadmap |

All outputs should distinguish observations, inferences and recommendations; cite sources where possible; flag missing or stale data; avoid invented urgency; and prioritize genuinely useful changes. Cross-domain synthesis should identify conflicts and opportunities rather than concatenate independent newsletters.

Initial proposed delivery times (local time, configurable): daily 07:00, weekly Thursday 15:00, monthly first day 07:00. Time zone, lookback windows, cutoffs, output length and overlap rules require review. No urgent interrupt notifications in the initial scope unless explicitly specified and approved.

## 4. Domains and integration boundaries

| Domain | Candidate source or integration |
| --- | --- |
| AI industry and education | ai-briefing |
| Calendar, commitments, travel | Authorized calendar and reservation data |
| Entertainment and recreation | Public event and venue sources, weather and relevant preferences |
| Purchase planning | project-budget |
| Price monitoring | open-shopper, when available |
| Fitness and journal | Authorized activity records, training plans and journal |
| Career and software projects | Goals, authorized project records and GitHub |

These are intended domains, not claims of implemented connectors. Prioritize a small useful vertical slice over connecting every source at once.

The independently useful repositories remain separate. AI Briefing remains responsible for its own research and editorial workflow; Ultra Instinct consumes its outputs through an explicit contract once available. The published AI Briefing README currently describes early development, so integration must not assume a working production briefing or API. ProjectBudget and OpenShopper are similarly independent; verify capabilities before integration. Calendar, events and other application-specific integrations may live inside Ultra Instinct unless independent utility warrants extraction.

Repository boundaries do not dictate runtime architecture. Consider in-process modules, files, CLI/package interfaces, APIs and MCP only in relation to actual requirements. Do not require microservices or a permanently running server up front.

## 5. Functional and operational requirements

- Configurable objectives, domains, cadence, source permissions and user preferences.
- Source provenance, timestamps and explicit data-access failures; no unsupported claims about inaccessible records.
- Durable run records, repeat-safe scheduling, duplicate suppression and recovery after interruption.
- Defined limits on model/tool calls, costs, retries and execution duration; degraded output or explicit failure rather than silently exceeding limits.
- User feedback that can be attributed to a briefing and configuration version; proposed preference updates must be inspectable and correctable.
- A read-only initial operating mode. Any later external action requires scoped authorization, auditability and separate design review.
- Independent source data and agent execution records; one provider must not implicitly become the source of truth for another.

## 6. Privacy, security and public repository policy

The source code, generic specifications, provider setup templates, synthetic fixtures and sanitized evaluation summaries may be public. Actual personal context, calendar entries, financial records, health records, journals, credentials and raw provider outputs remain outside the public repository. Use external configuration and secret storage; ignore local state; prevent sensitive data from entering traces, logs, tests, issue reports or commits. Publication of real evaluation data requires explicit review and consent.

Treat retrieved content as untrusted data; it cannot grant permissions or override agent instructions. Research source terms and retention constraints before enabling collection. Design for least privilege, revocable access and user control of stored context. Commercial providers must be evaluated only with data the user authorizes them to receive; privacy and capability differences are recorded, not bypassed.

## 7. Commercial comparison and evaluation

Maintain versioned provider setup notes for Dot and Duet: instructions, schedule, enabled integrations, permission scope, model/product version where visible, known limitations, dated configuration changes and sanitized findings. Do not claim an integration or scheduling capability before verifying it. Actual personalized prompts and exported outputs stay private.

Use two complementary evaluation tracks:
1. Controlled comparison: shared objectives, permitted inputs, reporting window, cutoff and expected outputs; normalize or explicitly record unequal access.
2. Native capability comparison: same high-level goal, with each product allowed to use its supported capabilities under equivalent privacy and action boundaries.

Start with prospective owner judgments. Where practical, blind and randomize outputs, compare paired runs, and retain failure/missing-run observations. Record run/configuration identifiers and source availability. Evaluate factual accuracy and grounding, relevance, discovery, cross-domain reasoning, actionability, brevity, delivery reliability, setup/maintenance effort and incremental cost. Track false alerts and significant omissions, not just attractive summaries. Use a simple baseline in addition to commercial comparisons when feasible. Automated judges may supplement but not replace human preference and factual checks.

Do not treat this single-user experiment as a universal product ranking. Finalize scoring anchors, sampling period and acceptance gates before judging results; avoid tuning on held-out evaluation examples.

## 8. Research questions before architecture acceptance

- What can current Dot and Duet actually do: scheduling, persistent context, connectors, outputs, feedback, proactive triggers and permissions? Record dated primary-source evidence and account-specific observed behavior separately.
- What existing open-source always-on agent systems and orchestration patterns are relevant? Compare reuse against a minimal implementation.
- What is the smallest useful briefing vertical slice, and what information contracts are required from AI Briefing and other projects?
- Which execution model best meets cadence, reliability and cost requirements: scheduled jobs, persistent worker, event-driven workflows or a combination?
- How should context, source evidence, run state, feedback and private data be stored, isolated and retained?
- What deployment targets, model selection, budgets, observability and operational guarantees are justified?
- How can the existing Claude Code / Codex /round development workflow be reused with proportionate safeguards?

Research must distinguish verified facts, assumptions, proposals and open questions. No architecture choices are accepted by this RFC alone.

## 9. Proposed sequencing

- M0: Accept the product RFC after research and independent review; record architecture decisions and a milestone plan. Establish repository hygiene and development safeguards before implementation.
- M1: Establish provider-neutral briefing contracts, evaluation rubric and documented commercial configurations; run a small commercial baseline where supported.
- M2: Deliver a minimal end-to-end custom briefing using authorized or synthetic inputs, with run records, budget limits and feedback capture.
- M3: Integrate AI Briefing when its usable output contract is available and add selected context domains based on evidence of utility.
- M4: Run longitudinal comparative evaluations; address measured weaknesses and decide whether to expand monitoring, cadence or action capabilities.

These are provisional stages, not implementation commitments. Specific exit criteria and issue breakdowns follow accepted architecture.

## 10. RFC acceptance criteria

- Owner approves scope, boundaries and initial use case.
- Research resolves or explicitly defers material architecture and provider uncertainties.
- Independent reviewer challenges privacy, security, evaluation validity, integration assumptions and operational complexity.
- Decisions and unresolved risks are recorded; implementation plan remains proportional to a single-user open-source application.

No production code, external agent configuration, data access, scheduled jobs or deployments are authorized by accepting this draft alone.
