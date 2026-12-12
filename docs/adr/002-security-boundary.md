# ADR 002 — Security boundary and the AI Briefing exception

- Status: Accepted by the owner on 2026-12-11 (pull request #9, merged 2026-12-12 01:31 UTC)
- Date: 2026-12-11
- Implements: RFC v0.2 sections 6 and 7.1; owner decisions D4, D9, D10 and D11

## Context

The RFC accepts cross-domain synthesis over untrusted text and private data, with deterministic controls that hold whatever the model or the classifier does, and a list of residual risks the owner has accepted. This ADR says where each control lives so that it can be tested and so that changing it needs the owner.

## Decision

### 1. Where each control lives

| Control (RFC 6.2) | Enforced by | Owner-only |
|---|---|---|
| Only allow-listed fields enter a prompt | A field allow-list in `config/`; the prompt builder accepts nothing else | Yes |
| Credentials never enter a prompt or a record | Adapters hold credentials; the prompt builder takes typed items only; a test asserts no secret value appears in any prompt or log | Rules: yes |
| The model has no tools | The model client exposes one call with no tool parameter | Client code is ordinary; a test fails if a tool is passed |
| Output is schema-valid and cites known items | Output schema in `schemas/`; rules in `src/ultra_instinct/validation/` | Yes |
| The model writes no links | A validation rule rejects any URL-like text in model output; links are attached by code from cited items | Yes |
| Rendering is safe | The export carries text and item references only; the consumer escapes and loads no remote resource (ADR-003) | Contract: yes |
| Preferences change only with approval | The preferences file is read-only to the run; proposals are written elsewhere as a diff | — |
| Nothing unscreened is synthesised | The synthesis stage accepts only items with a passing screening decision for this run | Rules: yes |
| Model files are data | Pinned revision and SHA-256 in `config/`; loaded from ONNX or safetensors; no `trust_remote_code`, no pickle | Yes |
| Dependencies are pinned | `uv.lock` with hashes; CI fails on a stale lock | Protected, not owner-only |

### 2. Credentials

Each source uses the narrowest read-only credential it offers. V1 holds two secrets: the model API key and a ProjectBudget read-only token. It holds no calendar credential and no email credential (ADR-003, ADR-004).

A credential broader than the data it reads is allowed only with a record in an ADR stating the narrower options considered, why each was rejected, and the compensating measure. Convenience is not a reason. No such exception exists today.

### 3. Prompt fields

The allow-list in RFC section 5.2 is the starting configuration. Purchase amounts, available budget and forecast figures may be included where a recommendation needs them (D9). Account identifiers, credentials and transaction-level records are never included. ProjectBudget's own results decide affordability; the model does not recompute them.

### 4. Quarantine

A quarantined item is excluded from the model's input and from the rendered briefing. The briefing carries a notice naming the source and a safe label. The text and links are available only through a local command on the host.

### 5. Exception to AI Briefing's consumer rule

AI Briefing's consumer guide says: "Never put any briefing content into a model prompt." The rule stays in force for the Home Assistant consumer.

Ultra Instinct's synthesis stage is a second, distinct consumer. It may place AI Briefing content in a model prompt only when all of these hold:

- the fields are limited to headline, summary, why it matters, class, confidence and item identifier;
- each item has been preprocessed and has passed screening in the same run;
- the call has no tools, and its output passes this ADR's validation;
- AI Briefing content shown to the reader is shown exactly as exported, or not at all if quarantined.

**Proposed amendment for the AI Briefing repository**, to be opened there as a pull request only on the owner's go-ahead (M0 issue 0.4):

> **A second consumer: Ultra Instinct's synthesis.** The rule above protects the Home Assistant email's model call and is unchanged. Ultra Instinct may place the fields `headline`, `summary`, `why_it_matters`, `class`, `confidence` and `item_id` of a valid, same-day briefing into a model prompt, under the conditions in Ultra Instinct ADR-002: per-item screening first, a call with no tools, validated output that contains no links, and verbatim display of anything shown. No other consumer may do so. Every other rule in this guide applies to Ultra Instinct unchanged.

### 6. Residual risks

The ten risks in RFC section 6.4 are accepted by the owner (D11) and are not restated here. Two follow-ups are binding:

- Model-written notes are marked as such in the briefing.
- Provider data handling (RFC section 6.5) is re-checked before M2 enables synthesis on real data, and whenever the model or provider changes.

## Consequences

- The security boundary is three places: `config/`, `schemas/` and `src/ultra_instinct/validation/`. A pull request touching any of them waits for the owner (ADR-006).
- The `validation` package must stay small. Code that merely calls a rule belongs elsewhere, or ordinary changes would start waiting for the owner.
- None of these controls prevents injected text from influencing what the synthesis says. That is risk R1 and it is accepted.
