# Epic 1 Context: A reproducible synthetic Program the copilot can only read

<!-- Compiled from planning artifacts. Edit freely. Regenerate with compile-epic-context if planning docs change. -->

## Goal

Generate a fictional 10-week ERP Program from a seed (Work Items with planted defects, finance, staffing, Transcripts with Speaker IDs, context data and seeded storylines), write a hidden answer key alongside it, and serve the Program week by week through a read-only MCP server. Every later epic reads data only through that server. The epic starts with the project scaffold and CI quality gates, so every story after it is checked automatically by tools rather than by the owner reading code.

## Stories

- Story 1.1: Project scaffold with enforced quality gates
- Story 1.2: Common Program data model with boundary validation
- Story 1.3: Seeded Program structure, Work Items and staffing
- Story 1.4: Contract, finance and contingency data
- Story 1.5: Program context data
- Story 1.6: Seeded storylines, data defects and the answer key
- Story 1.7: Meeting Transcripts with Speaker IDs and planted traps
- Story 1.8: Seed variability proven without exposing a held-out Program
- Story 1.9: Read-only MCP server over the synthetic Program

## Requirements & Constraints

- All data is synthetic and the repository is public: fictional names from committed pools, `example.com` emails, no secrets, real names, real client data or real career figures anywhere (code, tests, fixtures, traces).
- Same seed must give byte-identical structured output; snapshots contain only what was known by the end of their week.
- Invalid source records are quarantined with a reason and counted, never dropped silently. Seeded business defects are valid records, not schema errors.
- The answer key lives under `evals/` and must be unreachable from the source server.
- CI runs a deterministic layer only: format, lint, types, import rules, tests with coverage, secret scan. No API calls in CI.
- Secrets come only from environment variables listed by name, without values, in `.env.example`; `.env` is git-ignored.
- Quality bar: Python 3.12, Ruff (line length 100; rule sets E, F, W, I, N, UP, B, SIM, RUF, D Google, S, PL), mypy strict with the Pydantic plugin, coverage domain ≥ 95% and overall ≥ 85%. Test-first for all production code.

## Technical Decisions

- Hexagonal layout. Packages: `delivery_contracts` (shared Pydantic schemas), `delivery_copilot` with `domain`, `ports`, `application`, `agents`, `hooks`, `adapters`, `cli`, `bootstrap`; `mcp_delivery_data` (generator, committed data, read-only MCP server); `evals` (answer key, matcher, judge, runner). `tests/` mirrors `src/`.
- Dependency direction is fixed and enforced by import-linter in CI: `delivery_contracts` imports nothing from the project; `domain` imports only `delivery_contracts`; `application`, `agents`, `hooks` reach the outside only through `ports`; only `bootstrap` constructs adapters; `mcp_delivery_data` depends only on `delivery_contracts`; `evals` may use `application`, `domain`, `delivery_contracts`.
- Time and randomness are injected (`Clock`, seeded random source); no wall clock or global randomness outside adapters.
- Money is `Decimal`; datetimes are timezone-aware; source IDs keep their given form (e.g. `INT-402`).
- Generator output is stable JSON (sorted keys, `Decimal` as strings, records in ID order) under `src/mcp_delivery_data/data/<seed>/week-NN/`. Finance answer-key figures use the generator's own formulas, never `delivery_copilot.domain`.
- Stack: uv, Pydantic 2.x, MCP Python SDK 2.x (`MCPServer`, stdio), Claude Agent SDK 0.2.x pinned exactly, Typer pinned exactly; Ruff, mypy, pytest, import-linter, pre-commit, gitleaks. Exact versions in `uv.lock`.

## Cross-Story Dependencies

- 1.1 is the base for everything: package skeleton, checks and CI.
- 1.2 defines the schemas that 1.3–1.9 produce and serve; the answer-key schema is used by Epic 4.
- 1.3 → 1.4 → 1.5 → 1.6 → 1.7 build the generator in layers; 1.8 depends on the full generator; 1.9 serves its output and is the only data path for Epics 2–7.
