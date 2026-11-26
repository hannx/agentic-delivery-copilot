---
title: 'Story 1.1: Project scaffold with enforced quality gates'
type: 'chore'
created: '2026-11-26'
status: 'done'
route: 'dispatch'
review_loop_iteration: 0
baseline_commit: '936181edb8783d6dcd399311787823f289cc675f'
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/_bmad-output/implementation-artifacts/epic-1-context.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The repository has no code, no packaging and no checks, so nothing stops a later story from breaking style, types, tests, the AD-2 dependency direction or leaking a secret; the owner does not read code and must rely on tools.

**Approach:** Create the uv-managed Python 3.12 skeleton with every package of the architecture, configure Ruff, mypy strict, pytest with coverage, import-linter (AD-2), pre-commit and gitleaks, add a GitHub Actions workflow that runs the same deterministic checks, and prove each gate with tests written first.

## Boundaries & Constraints

**Always:** Python 3.12; Ruff line length 100 with rule sets E, F, W, I, N, UP, B, SIM, RUF, D (Google), S, PL; mypy strict with the Pydantic plugin; coverage overall ≥ 85% and domain ≥ 95% (domain gate skipped while `domain` has no statements); `uv.lock` committed; fake secrets are built at test runtime and only in temporary directories; CI makes no API calls and needs no secrets.

**Never:** product logic, data models or generator code (Stories 1.2+); real secrets, real names or real figures in any file; a literal secret-shaped string in the repository; network or LLM calls in tests.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Real skeleton | `uv run lint-imports` on the repo | all contracts kept, exit 0 | N/A |
| Broken layering | temp copy with `domain` module importing `adapters` | exit ≠ 0, output names the domain contract | N/A |
| Planted secret | temp git repo, staged file with a runtime-built token, `pre-commit run gitleaks` | hook fails | N/A |
| Domain empty | coverage JSON with 0 domain statements | domain gate passes as skipped | N/A |
| Domain under 95% | coverage JSON with domain at 90% | domain gate fails with the percentage | non-zero exit |

</frozen-after-approval>

## Code Map

- `pyproject.toml` -- new: project metadata, hatchling build listing four packages, dev dependency group, Ruff, mypy, pytest, coverage and import-linter config.
- `src/delivery_contracts/`, `src/delivery_copilot/{domain,ports,application,agents,hooks,adapters,cli,bootstrap}/`, `src/mcp_delivery_data/`, `evals/` -- new packages, each `__init__.py` with a one-line docstring. Remove `.gitkeep` from `src/delivery_copilot/` and `src/mcp_delivery_data/`; keep `evals/golden/`, `evals/rubrics/`.
- `tests/` -- mirrors `src/` and `evals/` (one dir per package, `.gitkeep` where no test yet); replace `tests/.gitkeep`.
- `.gitignore` -- already ignores `.env` and `.env.*`; add `!.env.example`, coverage outputs.
- `README.md` -- update status and add the check commands.

## Tasks & Acceptance

**Execution:**
- [x] `tests/test_skeleton.py` -- every package imports; every package dir has a mirror dir under `tests/` -- AC1.
- [x] `tests/test_quality_config.py` -- pyproject holds Python 3.12, rule sets, line length, mypy strict + Pydantic plugin, coverage 85; `uv.lock` exists; ruff format check, ruff check and mypy run clean as subprocesses -- AC1.
- [x] `tests/test_import_contracts.py` -- real repo passes; temp copy with bad domain import fails naming the contract -- AC2.
- [x] `tests/test_secret_scan.py` -- pre-commit gitleaks hook blocks a staged planted secret in a temp git repo; pre-commit config has ruff, mypy, gitleaks; CI workflow runs on push with format, lint, mypy, lint-imports, pytest --cov, domain gate and gitleaks, and references no API key -- AC3.
- [x] `tests/test_env_example.py` -- `.env.example` lists each expected secret with no value; `git check-ignore .env` succeeds -- AC4.
- [x] `tests/scripts/test_check_domain_coverage.py` + `scripts/check_domain_coverage.py` -- domain gate from coverage JSON (skip at 0 statements, fail under 95) -- AC1.
- [x] `.pre-commit-config.yaml`, `.github/workflows/ci.yml`, `.env.example` -- config that makes the tests pass.

**Acceptance Criteria:**
- Given a clean clone, when `uv sync` then `uv run ruff format --check`, `uv run ruff check`, `uv run mypy`, `uv run pytest` run, then all four pass.
- Given the repository, when `.env.example` is opened, then it lists `ANTHROPIC_API_KEY`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST`, `MISTRAL_API_KEY`, `SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN` without values.

## Implementation Notes

- Implemented directly in the build session (no subagent): all context was already loaded and the red runs had to be shown.
- Red run before any config or package existed: 29 failed, 3 errors, 2 passed (`.env` was already git-ignored; the mirror check was vacuous with no packages, while the package-set test failed).
- Green: 40 tests pass; ruff format/check, mypy strict, lint-imports (10 contracts kept), domain gate (skipped, 0 statements). Overall coverage 94%.
- Verified in a clean copy of only the files git would commit: `uv sync --locked` and every check pass.
- Added `.gitleaks.toml`: the existing commit has one gitleaks false positive (SHA-256 file hash in `_bmad/_config/files-manifest.csv`). Test-first: `test_repository_history_scans_clean` failed, then the narrow path allowlist made it pass.
- Ruff and pre-commit exclude `_bmad/`, `.agents/`, `.claude/` (vendored BMAD tooling). A first `ruff format` run touched those files; they were restored with `git checkout`.
- `tests/conftest.py` gives `repo_root` and `venv_bin`; tools run from the venv next to `sys.executable`, i.e. what `uv run` runs.
- Installed locally: gitleaks 8.30.1 (Homebrew), Python 3.12.16 (uv-managed), pre-commit hook in `.git/hooks`.
- Not verifiable here: CI on GitHub (no remote yet). The workflow is checked by tests and its steps were run locally.
- Not part of this story: `epics.md` and `wave-plan.md` changes came from another session.

## Spec Change Log

## Review Triage Log

| # | Layer | Finding | Verdict | Route | Evidence |
|---|---|---|---|---|---|
| 1 | blind, vgap, edge | gitleaks hook skipped for `_bmad/.agents/.claude` | false | patch (defensive) | Reproduced here: hook fails on a `.claude/` secret. Added `always_run` and a parametrized test anyway. |
| 2 | vgap, blind | only the domain contract proven broken | medium | patch | Test now plants one violation per contract (11). |
| 3 | blind | copilot may import `evals` (answer key) | medium | patch | New contract "Copilot never imports evals or the source server". |
| 4 | blind | domain gate passes when no domain path matches | medium | patch | Now fails: `domain/__init__.py` is always measured. |
| 5 | blind, edge | missing/invalid coverage report gives traceback | low | patch | `main` returns 2 with a message; tests added. |
| 6 | blind, edge | gitleaks tarball not checksum-verified | medium | patch | CI checks `sha256sum` against release checksums. |
| 7 | blind, edge | mypy/lint-imports hooks skip config-only changes | low | patch | `always_run`, no type filter. |
| 8 | blind | allowlist covers whole manifest file | low | patch | Path AND 64-hex regex. |
| 9 | blind, edge | gitleaks missing locally gives FileNotFoundError; clean clone with only uv fails | low | patch | Fixture fails with install hint; README states gitleaks ≥ 8.24 as prerequisite. |
| 10 | edge | `.envrc`, `*.env` not ignored | low | patch | Added; test added. |
| 11 | edge | check-ignore exit 128 read as "not ignored" | low | patch | Asserts exit in {0, 1}. |
| 12 | edge | push trigger with branch filter passes; continue-on-error/if passes | low | patch | Tests assert unfiltered push and no soft steps. |
| 13 | blind | CI hygiene (timeout, concurrency, cache) | low | patch | Added. |
| 14 | blind | `LANGFUSE_HOST` is not a secret | low | patch | Header comment says it is a URL setting. |
| 15 | edge | partial test runs fail 85% threshold | low | patch | README: use `--no-cov` for partial runs. |
| 16 | edge | `__main__` lines uncovered | low | patch | `exclude_also` in coverage config. |
| 17 | blind, vgap | `uv.lock` not in diff | false | reject | Excluded from the review diff on purpose; present and committed with the story. |
| 18 | blind, edge | domain may import external I/O packages | medium | defer | AD-2 hardening; needs an agreed external deny-list once real deps arrive. |
| 19 | blind | "secrets only in bootstrap" not enforced | medium | defer | No code reads env yet; enforce with bootstrap's first story. |
| 20 | blind | actions pinned to tags, not SHAs | low | defer | Supply-chain hardening once the GitHub remote exists. |
| 21 | vgap | ruff/mypy/lint-imports hooks only checked by id | medium | defer | Filed as defer; CI runs the same commands directly. |
| 22 | blind | tools run twice in CI | low | reject | Intended: tests prove the AC gates. |
| 23 | edge | 94.95% shown as "95.0% FAILED" | low | reject | Rare; cosmetic. |
| 24 | edge | extra CLI args ignored; missing `summary` key; duplicate `.env.example` keys; bracket `secrets[...]`; pytest outside venv; namespace packages | low/false | reject | Unlikely in everyday use; coverage.py always writes `summary`. |

## Design Notes

- `evals` stays a top-level package (the answer key lives under `evals/`, AD-3), so the build uses hatchling with an explicit package list rather than one `src` root.
- Import contracts follow the AD-2 diagram: one forbidden contract per layer. `cli` must not import `adapters` directly (indirect via `bootstrap` allowed).
- pre-commit hooks are `repo: local` (`uv run ...`, system `gitleaks`), so they need no network. CI installs a pinned gitleaks release (8.30.1, the local version).
- Test helpers find tools in the venv next to `sys.executable`, so tests run what `uv run` runs.

## Verification

**Commands:**
- `uv sync` -- expected: lock resolved, venv created
- `uv run ruff format --check && uv run ruff check && uv run mypy && uv run lint-imports` -- expected: all exit 0
- `uv run pytest` -- expected: all pass, coverage ≥ 85%
- `uv run python scripts/check_domain_coverage.py coverage.json` -- expected: domain gate skipped (no statements)
