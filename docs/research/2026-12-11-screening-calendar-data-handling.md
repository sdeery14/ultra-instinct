# Follow-up research: injection screening, calendar access, provider data handling

- Date: 2026-12-11
- Status: research input to RFC v0.2; no model, threshold or access path is selected here
- Companions: [initial research](2026-12-11-initial-research.md), [RFC v0.1 review](2026-12-11-rfc-v0.1-review.md)

Labels are as in the initial research report: **Verified** (primary source read on this date), **Reported** (secondary source), **Inferred**, **Proposed**. Benchmark figures published by a model's own authors are marked "vendor". Web pages were read through a summarising tool; re-check wording before quoting.

## 1. Prompt-injection classifiers

### 1.1 Candidates

| Model | Licence and access | Size | Notes |
| --- | --- | --- | --- |
| `meta-llama/Llama-Prompt-Guard-2-22M` | Llama 4 Community License plus acceptable-use policy; gated download | 70.8M total parameters; 283 MB; community int8 ONNX export 72.5 MB | 512-token window; English-focused; benign or malicious |
| `meta-llama/Llama-Prompt-Guard-2-86M` | Same | 278.8M total parameters; 1.1 GB; no int8 export found | 512 tokens; multilingual |
| `leolee99/PIGuard` (formerly InjecGuard) | MIT; ungated | 184M parameters; 738 MB; community fp16 ONNX 369 MB | Designed to reduce false positives on trigger words; ships custom model code |
| `protectai/deberta-v3-base-prompt-injection-v2` | Apache-2.0; ungated | 184M parameters; 738 MB; official ONNX | English only; **archived and unmaintained** since July 2026 |
| `protectai/deberta-v3-small-prompt-injection-v2` | Apache-2.0; gated (contact details) | 142M parameters; 568 MB; official ONNX | Covered by the same unmaintained notice |

All rows Verified from Hugging Face model metadata and cards. Excluded after review: Sentinel models (0.4B parameters or more, restrictive licences), `guardion/ModernGuard-1` (no licence stated), and the older deepset and fmops classifiers (they flag nearly all benign text containing trigger words).

**Licence points.** The Llama 4 licence requires a "Built with Llama" notice and a copy of the agreement on redistribution, and use under Meta's acceptable-use policy. Downloading at install time without bundling should leave an Apache-2.0 or MIT application unaffected, but each user must accept the gate. (Licence terms Verified; the compatibility reading is Inferred and is not legal advice.)

### 1.2 Published and independent results

Vendor figures (Verified as published, not independently reproduced):

| Model | Vendor claim |
| --- | --- |
| Prompt Guard 2 22M | Recall 88.7% at 1% false positive rate; AgentDojo attack prevention 78.4% |
| Prompt Guard 2 86M | Recall 97.5% at 1% false positive rate; AgentDojo attack prevention 81.2% |
| Protect AI v2 base | Recall 99.74%, precision 91.59% on its own held-out set |

Independent comparison of 15 detectors, "Passing the Test You Trained On" (arXiv 2610.03448, October 2026; Verified):

| Detector | False positives on general text | Recall on AgentDojo at 1% FPR | Recall on BIPIA | False positives on benign tool output |
| --- | --- | --- | --- | --- |
| Prompt Guard 2 22M | 0.3% | 60.9% | 31.7% | 0.0% |
| Prompt Guard 2 86M | 0.1% | 69.4% | 10.4% | 0.6% |
| PIGuard | 9.4% | 2.1% | 95.1% | 29.5% |
| Protect AI v2 base | 3.8% | 0.5% | 0.7% | 30.1% |
| Protect AI v2 small | 1.6% | 7.6% | 1.4% | 12.1% |

The paper notes that PIGuard's BIPIA score reflects training on BIPIA inputs, that rankings do not transfer between benchmarks, and that detectors should be evaluated on the deployment's own inputs at a low false positive rate.

Other findings (Verified):

- **Trigger-word false positives.** On NotInject (339 benign samples containing attack-like words), PIGuard classifies 87.3% correctly, Protect AI v2 56.6%, and the first Prompt Guard 0.9% (arXiv 2410.22770). Prompt Guard 2 was not tested there.
- **Character-level evasion.** Emoji and Unicode-tag smuggling evade classifiers at very high rates; average character-injection success was about 70% against Meta's Prompt Guard and 20% against Protect AI v2 (arXiv 2504.11168).
- **Adaptive attacks.** Search-based attacks exceeded 90% success against Protect AI and Prompt Guard and reached 71% against PIGuard (arXiv 2510.09023). The authors call detectors "a useful–but limited–component of a broader defense strategy".
- **Long inputs.** Meta advises splitting inputs over 512 tokens into segments and fine-tuning on application data. It publishes no threshold guidance.
- **No test of the hard case.** No public evaluation covers benign security news that quotes injection attacks.

### 1.3 Running on a Raspberry Pi

- `onnxruntime` 1.32.0 ships Linux arm64 wheels for Python 3.11 to 3.14. (Verified)
- The 22M int8 export (72.5 MB) should fit a 512 MB container. A 184M-parameter model needs int8 quantisation or about 1 GB. The 86M model at full precision does not fit. (Weights Verified; resident memory Inferred)
- A comparable base-size encoder, int8, at 512 tokens on a Pi 5 measured about 1.3 s per input and 216 MB peak memory under a different runtime. (Verified as an anchor only)
- Items here are a few sentences and number in the tens per day, so memory is the constraint and latency is not. (Inferred)
- No published accuracy figures exist for the int8 exports, and the ONNX exports of Prompt Guard 2 and PIGuard are community-made. Both must be checked. (Verified absence)

### 1.4 Deterministic screening rules

From the OWASP prompt-injection cheat sheet and related notes (Verified unless marked):

- Cap length before other processing.
- Normalise (NFKC) and strip Unicode tag characters and zero-width characters, repeating until stable.
- Forward the cleaned copy to the model. Screening a clean copy while forwarding the original defeats the step.
- Match instruction phrases, not single words. OWASP states this is "not a security boundary".
- Phrase rules will fire on security news that quotes attacks, so treat a match as a signal, not a block. (Inferred)

### 1.5 Datasets for a small evaluation

| Dataset | Licence | Use |
| --- | --- | --- |
| `leolee99/NotInject` | MIT | Benign text with trigger words |
| `microsoft/llmail-inject-challenge` | MIT | Indirect injection in email; subsample |
| `Lakera/gandalf_ignore_instructions` | MIT | Direct instruction-override attacks |
| `deepset/prompt-injections` | Tagged Apache-2.0; metadata says CC BY 4.0 | Mixed; resolve the conflict before use |
| BIPIA | Unclear; repository archived | Indirect injection; licence must be confirmed |

Licences Verified from dataset metadata. A hand-built set of benign security-news items is needed because none exists publicly. (Inferred)

### 1.6 Shortlist to evaluate

1. **Prompt Guard 2 22M, int8 ONNX.** Lowest independent false positive rate and the only candidate that clearly fits 512 MB. Costs: gated Llama licence, community export, unknown behaviour on security news.
2. **PIGuard.** Permissive licence and built against trigger-word false positives. Costs: larger, weak recall on agent-style attacks in the independent study.
3. **Protect AI v2 small.** Permissive baseline with an official ONNX export. Costs: unmaintained, weak independent recall.

A rules-only arm and a no-screening arm complete the comparison. No selection is made here.

## 2. Google Calendar access

### 2.1 The February 2027 change

- Google's post of 24 November 2026 says "Technical enforcement begins on February 1, 2027" and that "AI agents or similar access tools must use Workspace MCP servers or the Workspace CLI". (Verified)
- The documented consequence of calling the REST API directly is a quota tier, not a block: such tools "are limited to Standard Tier quotas". The Standard tier for the Calendar API is 600 requests a minute per user, at no cost. (Verified)
- The governing terms apply where the tool "is or is driven by an AI Agent, an AI Harness or an AI model". Google contrasts this with "deterministic app calls". (Verified)
- Neither the post nor the terms mention personal accounts. (Verified absence)
- A fixed-schedule collector whose requests are chosen by code is plausibly not "driven by" a model, and the worst documented case is a quota far above this project's needs. Google has not addressed the pattern of deterministic collection followed by model summarisation. (Inferred)

### 2.2 Read-only options

| Option | Privilege | Burden | Notes |
| --- | --- | --- | --- |
| Home Assistant REST (`calendar.get_events`) | Pi holds no Google credential, but a Home Assistant long-lived token grants that user's full API access | Low if the Google Calendar integration is already installed | Returns summary, description, start, end, location |
| Calendar API, personal-mode OAuth client | `calendar.events.owned.readonly` is the narrowest scope that returns event text | One-time OAuth setup; personal mode avoids the seven-day token expiry of testing status | Cleanest standalone path; personal mode cannot be changed later |
| Secret iCal address | Unscoped bearer URL for one whole calendar | Lowest | Revocable by reset; refresh latency undocumented |
| Workspace CLI or Calendar MCP server | Read-only scope bundles exist | New dependency; interactive sign-in must be done ahead of time | Hold as a fallback if Google classifies the application as an agent |
| CalDAV, service account | No advantage | — | — |

All rows Verified from Google and Home Assistant documentation; the ranking is Proposed.

Not verified: whether Home Assistant's Google integration is installed and set read-only on the owner's instance; whether personal mode is open to consumer accounts (implied, not stated).

## 3. Model-provider data handling

### 3.1 Anthropic API (Console key, Commercial Terms)

The five pages listed under "Data handling" in section 5 were read again on 2026-12-11 for exact wording. All points are Verified unless marked.

- **Training.** Commercial Terms, section B: "Anthropic may not train models on Customer Content from Services." The Privacy Center adds that feedback a customer explicitly submits may be used.
- **Default retention.** The Privacy Center (dated 1 July 2026) says: "we automatically delete inputs and outputs on our backend within 30 days of receipt or generation", with exceptions. The API documentation (undated) says: "Conversation content (your prompts and Claude's outputs) is not retained by default; the exception is Covered Models, which require 30-day retention." The pages do not reconcile these. Plan on up to 30 days.
- **Safety flags.** Privacy Center: "We retain inputs and outputs for up to 2 years and trust and safety classification scores for up to 7 years" when content is flagged by automated trust and safety systems as violating the Usage Policy. The API documentation confirms the 2-year figure applies "even with ZDR or HIPAA arrangements in place".
- **Law.** "In all cases, we may retain your chats or sessions as required by law".
- **Feedback.** Data associated with a feedback submission is kept for 5 years. The page describes the chat feedback button; whether API traffic can generate feedback is not stated.
- **Covered Models.** Fable 5, 5.1, 5.2 and Mythos 5, 5.1, 5.2. "Prompts and model completions are retained for at least 30 days and then automatically deleted" unless under safety investigation or legal hold, with automated safety review. Zero data retention is unavailable for them "unless expressly authorized". The page says its policies "apply only to the models listed"; that Opus, Sonnet and Haiku are outside it is Inferred from the list.
- **Zero data retention.** "To request ZDR for your organization, contact the Anthropic sales team." Per organisation. It does not cover Console use.
- **Feature storage.** Files API: "retained until explicitly deleted". Message Batches: "29-day retention". Code execution: container data "up to 30 days". Managed Agents: transcripts "persist until you delete them". Prompt caching: prompts and outputs "are not stored". Structured outputs: prompts and outputs "are not stored. Only the JSON schema is cached, for up to 24 hours since last use."
- **This application.** A plain Messages call with structured output, to a model outside the Covered list, falls under the default retention plus the safety-flag and legal exceptions. (Inferred)

### 3.2 OpenAI API

- API data is not used for training unless the customer opts in. (Verified)
- Abuse-monitoring logs, which may contain prompts and responses, are kept up to 30 days; zero data retention needs prior approval. (Verified)

## 4. Not verified

- Whether a Prompt Guard successor exists.
- Prompt Guard 2's behaviour on NotInject, and any model's behaviour on security news.
- Measured latency and memory of these models on a Raspberry Pi; accuracy of int8 exports.
- Provenance of the community ONNX exports.
- Licences of BIPIA and several smaller datasets.
- Whether Google's enforcement will ever block requests, and how it treats this application's pattern.
- Whether the Anthropic Console stores request bodies in logs.

## 5. Sources

Classifiers
- https://huggingface.co/meta-llama/Llama-Prompt-Guard-2-86M
- https://huggingface.co/gravitee-io/Llama-Prompt-Guard-2-22M-onnx
- https://huggingface.co/leolee99/PIGuard
- https://huggingface.co/protectai/deberta-v3-base-prompt-injection-v2
- https://github.com/protectai/llm-guard
- https://arxiv.org/abs/2610.03448
- https://arxiv.org/abs/2410.22770
- https://arxiv.org/abs/2504.11168
- https://arxiv.org/abs/2510.09023
- https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html
- https://pypi.org/project/onnxruntime/

Calendar
- https://workspaceupdates.googleblog.com/2026/11/mcp-servers-cli-standardized-usage-tiers-now-available.html
- https://developers.google.com/workspace/tools-safety
- https://workspace.google.com/terms/ai-tools
- https://developers.google.com/workspace/calendar/api/auth
- https://support.google.com/cloud/answer/15549945
- https://support.google.com/calendar/answer/37648
- https://www.home-assistant.io/integrations/google/
- https://www.home-assistant.io/actions/calendar.get_events/

Data handling
- https://www.anthropic.com/legal/commercial-terms
- https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data
- https://platform.claude.com/docs/en/manage-claude/api-and-data-retention
- https://support.claude.com/en/articles/15425695
- https://developers.openai.com/api/docs/guides/your-data
