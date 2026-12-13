# Repository safeguards

What the repository's checks do, what the owner has to configure in GitHub, and how to confirm it works. This implements [ADR-006](../adr/006-development-workflow-and-merge-authority.md).

Nothing in this document is applied automatically. The settings in section 3 are changed by the owner in the GitHub web interface. No agent changes them.

## 1. What exists

| Piece | File | What it does |
|---|---|---|
| CI workflow | `.github/workflows/ci.yml` | Three jobs on every pull request and on pushes to `main` |
| Offline guard | `scripts/offline_guard.py` | pytest plugin that makes any non-loopback network access in a test raise an error |
| Path policy | `scripts/merge_eligibility.py` | The one definition of protected and owner-only paths |
| Code owners | `.github/CODEOWNERS` | Generated from the path policy; names the owner for every owner-only path |
| `/round` skill | `.claude/skills/round/`, `scripts/round_*.py`, `scripts/pr_wait.py`, `scripts/review_threads.py` | Works a milestone's issues into pull requests, and merges the eligible ones |
| Ruleset on `main` | GitHub settings | Requires pull requests and passing checks. **Not configured yet** (section 3) |
| Codex review | GitHub and Codex settings | Automatic review of pull requests. Already active on this repository |

### What the checks cover today

| Job (exact check name) | Covers | Does not cover yet |
|---|---|---|
| `Lint and types` | Ruff lint, Ruff format, strict mypy over `src/`, `scripts/` and `tests/` | Behaviour; that is the tests' job |
| `Tests (offline)` | The application's tests, the offline guard's tests, the path policy tests and the round workflow tests, with the guard forced on | Anything that needs the network, a key or the host |
| `Secret scan` | gitleaks over the full Git history | Secrets outside Git; push-time prevention (section 3.4) |

## 2. How the pieces are kept safe

- **No secrets.** No workflow reads a repository secret. CI needs no API key.
- **Least privilege.** `ci.yml` has `contents: read` only.
- **Forks.** `ci.yml` runs on `pull_request`, which gives a fork a read-only token and no secrets. No workflow uses `pull_request_target`.
- **Pinned inputs.** The one third-party action, `actions/checkout`, is pinned to a commit. `uv` and `gitleaks` are downloaded at fixed versions and verified against SHA-256 checksums. Python dependencies come from `uv.lock`, and CI fails if the lock is out of date.
- **Offline tests.** Dependencies are installed before the tests start. The tests then run with the offline guard forced on from the workflow, so editing `tests/conftest.py` does not switch it off in CI.
- **One list of paths.** `CODEOWNERS` is generated from `scripts/merge_eligibility.py`, and a test fails if the file, the script or the table in `AGENTS.md` drift apart.
- **Fail closed.** If the changed-file list of a pull request cannot be read, is empty, or cannot be confirmed complete, the round does not merge it.

### Known limits

- The agent works under the owner's GitHub account. The ruleset applies to that account too, but nothing distinguishes the agent from the owner. ADR-006 states the risk.
- The offline guard stops accidental network use from Python. It is not a sandbox.
- `tests/conftest.py` and the tooling tests are not protected paths. A change that weakens them is caught by review.
- `CODEOWNERS` assigns ownership only. Nothing requires code-owner review, and it should stay that way: the owner is the author of every pull request and cannot approve their own.

## 3. Settings for the owner to configure

Do these after the pull request that adds this file is merged, so that the check names exist.

### 3.1 Ruleset on `main`

Settings → Rules → Rulesets → New ruleset → New branch ruleset.

| Setting | Value |
|---|---|
| Ruleset name | `main` |
| Enforcement status | Active |
| Bypass list | Empty |
| Target branches | Include default branch |
| Restrict deletions | On |
| Block force pushes | On |
| Require linear history | On |
| Require a pull request before merging | On |
| — Required approvals | 0 |
| — Require review from Code Owners | Off |
| — Require conversation resolution before merging | On |
| — Allowed merge methods | Squash only |
| Require status checks to pass | On |
| — Require branches to be up to date before merging | On |
| — Status checks | The three names below, source GitHub Actions |

Required status checks, exactly as written:

```text
Lint and types
Tests (offline)
Secret scan
```

`scripts/pr_wait.py` compares these names with `.claude/skills/round/config.json` and refuses to continue if they differ.

### 3.2 Repository options

| Where | Setting | Value |
|---|---|---|
| Settings → General → Pull Requests | Allow squash merging | On |
| Settings → General → Pull Requests | Allow merge commits | Off |
| Settings → General → Pull Requests | Allow rebase merging | Off |
| Settings → General → Pull Requests | Allow auto-merge | Off |
| Settings → General → Pull Requests | Automatically delete head branches | On |
| Settings → Actions → General → Workflow permissions | Default permissions | Read repository contents and packages permissions |
| Settings → Actions → General → Workflow permissions | Allow GitHub Actions to create and approve pull requests | Off |
| Settings → Actions → General → Fork pull request workflows | Approval for running workflows | Require approval for all external contributors |

"Allow auto-merge" stays off. The round's merge command does not use it: it merges a pull request that is clean now, or fails.

### 3.3 Labels

Nothing to do. The round creates `ready-for-owner` and `needs-human` the first time it runs.

### 3.4 Secret protection

Settings → Advanced Security. Turn on **Secret Protection** and **Push protection**.

### 3.5 Codex review

Codex already reviews pull requests here. Confirm in the Codex code-review settings that automatic reviews are on for `sdeery14/ultra-instinct`. Codex reads `AGENTS.md`, including its "Code review guidelines". A review can be requested by hand with the comment `@codex review`.

Codex's review is not a required status check. Unresolved review threads block merging through "Require conversation resolution".

## 4. Confirm it works

Use throwaway pull requests and close them without merging. An agent can prepare them at your request.

| # | Test | Expected |
|---|---|---|
| 1 | A pull request that adds a failing test | `Tests (offline)` fails; the merge button is blocked |
| 2 | A direct push to `main`, and a force push | Both rejected |
| 3 | A pull request with an unresolved review comment | Merge blocked until resolved |
| 4 | A pull request whose branch is behind `main` | Merge blocked until updated |
| 5 | `uv run python scripts/pr_wait.py <pr> --once` on any open pull request | One JSON line; exit code 0, not 3 |
| 6 | `/round "M0 Foundations" --dry-run` | A plan listing the ready issues; nothing is changed |

## 5. Things to know

- **`uv` version.** CI pins `uv` 0.9.9. Use the same version locally when changing `uv.lock`.
- **Updating a pinned tool** (the checkout action, `uv`, `gitleaks`) means changing a version and its checksum or commit together in `.github/workflows/`. That is an owner-only change.
- **Returning to manual merging.** Set `merge_authority` to `owner-only` in `.claude/skills/round/config.json`.
