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

## Synthetic Program data and the MCP server

The development Program (seed 42) is committed: its weekly snapshots in `src/mcp_delivery_data/data/42/week-01 ... week-10/`, its answer key in `evals/answer_keys/42/answer_key.json`. Both are byte-identical to a fresh generator run (a test checks this). Every other seed is git-ignored, so held-out data never reaches the repository.

```bash
uv run python -m mcp_delivery_data.generator --seed 42   # regenerate the committed data
uv run python -m mcp_delivery_data.server                # serve seed 42 over MCP (stdio)
uv run python -m mcp_delivery_data.server --seed 7 --data-root DIR   # serve another generated seed
```

`DIR` must contain `<seed>/week-NN/` as written by `generator --seed N --out DIR`, and must not contain the answer key (write it elsewhere with `--answer-key-out`).

The server waits for an MCP client on stdin/stdout. It offers seven read-only tools and nothing else (no resources, prompts or writes): `list_programs`, then `get_program`, `get_work_items`, `get_staffing`, `get_finance`, `get_context` and `get_transcripts`, each taking a Program ID (`PRG-ERP`) and a week (1-10) and returning the Program as known at the end of that week. These operations and their datasets are the source interface in `src/delivery_contracts/source.py`; `tests/test_source_contract.py` checks every source against it. The server refuses a data root that sits inside an `evals` folder, or has an `evals` folder or `answer_key.json` directly in it or anywhere in the served seed folder (any letter case), so the answer key is never reachable through it.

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
