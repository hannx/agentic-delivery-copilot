# Agentic Delivery Copilot

A multi-agent delivery copilot built on the Claude Agent SDK (Python): reads a program's work items, budget and staffing, finds risks, forecasts margin, drafts the weekly status, and sends nothing without human approval. All data is synthetic.

Status: Phase 1 build. Planning is in `_bmad-output/planning-artifacts/`; the project scaffold and quality gates are in place (Story 1.1).

## Checks

Requires [uv](https://docs.astral.sh/uv/) and [gitleaks](https://github.com/gitleaks/gitleaks) 8.24 or newer (`brew install gitleaks`); CI pins 8.30.1.

```bash
uv sync
uv run pre-commit install
uv run ruff format --check && uv run ruff check && uv run mypy && uv run lint-imports
uv run pytest
uv run python scripts/check_domain_coverage.py coverage.json
```

When running only some tests, add `--no-cov`: the 85% coverage threshold applies to the full suite.

CI (`.github/workflows/ci.yml`) runs the same checks plus a gitleaks scan on every push, with no API calls. Secrets are listed by name in `.env.example`; copy it to `.env` (git-ignored) to run against real services.

## Layout

- `docs/research/` — technology research (input to the brief)
- `_bmad/`, `.claude/skills/`, `.agents/skills/` — BMAD method install (Claude Code and Cursor)
- `_bmad-output/` — BMAD artifacts: brief, PRD, architecture, stories
- `src/delivery_contracts/` — shared schemas (source data model, answer key, Signal)
- `src/delivery_copilot/` — domain, ports, application, agents, hooks, adapters, cli, bootstrap
- `src/mcp_delivery_data/` — custom MCP server over synthetic data
- `data/synthetic/` — generated delivery data
- `evals/` — answer key, golden dataset, rubrics, eval runner
- `tests/` — mirrors `src/` and `evals/`
- `scripts/` — repository tooling (domain coverage gate)
