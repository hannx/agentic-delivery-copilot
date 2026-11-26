# Deferred Work

- source_spec: `_bmad-output/implementation-artifacts/spec-1-1-project-scaffold-with-enforced-quality-gates.md`
  summary: Forbid I/O and SDK packages in delivery_copilot.domain via import-linter include_external_packages.
  evidence: The domain contract checks only project modules; domain could import httpx/sqlite3/an SDK and all gates pass.
- source_spec: `_bmad-output/implementation-artifacts/spec-1-1-project-scaffold-with-enforced-quality-gates.md`
  summary: Enforce that environment variables (secrets) are read only in delivery_copilot.bootstrap.
  evidence: AD-11 rule is documented but no lint rule or test checks os.environ/os.getenv use outside bootstrap.
- source_spec: `_bmad-output/implementation-artifacts/spec-1-1-project-scaffold-with-enforced-quality-gates.md`
  summary: Pin GitHub Actions to commit SHAs.
  evidence: actions/checkout and astral-sh/setup-uv use movable tags; do it once the GitHub remote exists.
- source_spec: `_bmad-output/implementation-artifacts/spec-1-1-project-scaffold-with-enforced-quality-gates.md`
  summary: Prove the ruff, mypy and lint-imports pre-commit hooks block bad code, like the gitleaks hook test.
  evidence: Those hooks are only checked by id; CI still runs the same commands, so only the local half is unverified.
