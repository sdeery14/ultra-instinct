# ADR 006 — Development workflow and merge authority

- Status: Accepted by the owner on 2026-12-11 (pull request #2, merged 2026-12-12 01:31 UTC)
- Date: 2026-12-11
- Implements: RFC v0.2 section 12, owner decision D12

## Context

The owner wants development to proceed through independently reviewed pull requests that merge without the owner pressing the button for each one, with the owner's attention kept for decisions, testing and feedback.

AI Briefing already has this workflow. It started with the owner merging everything (its ADR-011), found that unworkable within days (ADR-013), and found a two-round fix limit stalled pull requests on trivial findings (ADR-014). In AI Briefing more than half of merged pull requests still waited for the owner, because its owner-only list was wide.

## Decision

1. **Reuse AI Briefing's `/round` workflow as it stands today**, with its tests: the skill, `round_plan.py`, `round_outcome.py`, `pr_wait.py`, `review_threads.py`, `round_lib.py`, `merge_eligibility.py` and the offline guard. This ADR starts where AI Briefing's ADR-011, ADR-013 and ADR-014 ended; it does not repeat their history.
2. **One issue, one branch, one pull request.** Issues are written by the owner (or accepted by the owner) in a milestone, with a "Done when" section and `Depends on: #n` lines.
3. **Independent review is required.** Codex reviews every pull request. The round does not merge until the review of the head commit is complete and every thread is resolved.
4. **The round merges eligible pull requests.** A pull request is merged by `scripts/round_outcome.py merge` and by no other route, when all of these hold:
   - every required check passes;
   - the Codex review of the head commit is complete and every thread is resolved;
   - it is not labelled `needs-human`;
   - GitHub reports it mergeable and up to date;
   - it touches no owner-only path.
5. **Owner-only paths are the five categories of D12, defined narrowly:**

   | Category | Paths |
   |---|---|
   | Architecture decisions | `docs/rfc/**`, `docs/adr/**` |
   | Security boundary and permissions | `config/**`, `schemas/**`, `src/ultra_instinct/validation/**` |
   | Deployment configuration | `deploy/**`, container and Compose files |
   | Development safeguards | `.github/**`, `.claude/**`, `scripts/**`, `AGENTS.md`, `CLAUDE.md`, `CODEOWNERS` |

   Permissions (source scopes and credential templates) live in `config/`, so they share a category with the security boundary. A pull request touching any of these is labelled `ready-for-owner` and waits.
6. **Other protected paths are declared, not owner-only.** Prompts, evaluation code, migrations, dependencies, and golden and recorded test files must be named in the pull request description and reviewed closely, but the round may merge them. This is narrower than AI Briefing, where migrations, evaluation code and `config/` all waited for the owner.
7. **Fix rounds.** At most two per pull request, then one further round only for small, valid, undisputed findings that touch no protected path. After that the pull request is labelled `needs-human`.
8. **A P0 finding stops the round.** The agent does not attempt a fix.
9. **The list is defined once**, in `scripts/merge_eligibility.py`. `.github/CODEOWNERS` is generated from it, and tests fail if the script, `CODEOWNERS` and the table in `AGENTS.md` drift apart.

## Not carried over

- **The merge-eligibility report workflow.** In AI Briefing this `pull_request_target` workflow has ended in `startup_failure` on every run since 2026-12-03, after succeeding 44 times; the workflow file had not changed and the cause is not visible from the repository. It is informational only: the round asks `merge_eligibility.py` directly. It is left out here. If the owner wants the report in the pull request view later, it returns once the cause is known in AI Briefing.
- **The `--auto` flag on the merge command, and the step that switched auto-merge off again.** AI Briefing's command could arm a later merge if a pull request became blocked between the check and the merge. Here the command merges at once or fails, and nothing in the tooling can enable or disable auto-merge.
- **The fixtures licence manifest check.** There are no third-party fixtures. It returns with the screening evaluation data in M2, if that data is committed.
- **AI Briefing's project-specific owner-only paths** (source catalogue, benchmark answer key, evaluation code).

## Consequences

- The agent acts under the owner's GitHub account. Nothing technical stops it merging another way; the control is the ruleset (required checks, resolved conversations, no direct pushes), the merge command's own checks, and these instructions. AI Briefing's ADR-013 accepted the same risk.
- Because prompts and dependencies are not owner-only, a quiet change to either relies on Codex review and the pull request declaration. If that proves too loose, widening the list is a one-line change to `merge_eligibility.py` and a new ADR.
- Setting `merge_authority` to `owner-only` in `.claude/skills/round/config.json` returns to the owner merging everything.
- The owner configures the ruleset once ([repository safeguards](../operations/repository-safeguards.md)). Until then `pr_wait.py` reports that the configuration disagrees with the repository and the round merges nothing.
