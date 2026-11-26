# Epic 2 Context: A weekly Run Report built entirely by code

<!-- Generated from planning artifacts. Regenerate with compile-epic-context if planning docs change. -->

## Goal

The Delivery Manager (DM) starts a Weekly Run from the CLI. With no LLM call and no API key, the run gives her a self-contained Run Report in which every figure is computed by code: Margin vs Plan, burn, forecast, EVM and Earned Schedule, contingency, Risk Score banding, code-detected data defects and reopened Work Items, trends against last week and data-gap notices. The epic sets up the parts every later epic builds on: Program configuration, the Fact Registry, the Signal model with code-assigned identity, the Signal link function (which is also the eval matcher), and append-only state. When the AI analysts arrive in Epic 3, they add judgment on top of a deterministic, already-trustworthy base.

## Stories

- Story 2.1: Program configuration and a Weekly Run command that loads a week
- Story 2.2: Run Report page with data-gap notices
- Story 2.3: Signal model, identity and the link function (eval matcher)
- Story 2.4: Fact Registry with Margin vs Plan, burn and forecast
- Story 2.5: Earned Value and Earned Schedule
- Story 2.6: Contingency drawdown with its causes
- Story 2.7: Risk matrix banding and code-detected RAID Signals
- Story 2.8: Data defects and reopened Work Items found by code
- Story 2.9: Finalise a week and see trends against last week

## Requirements & Constraints

- Numbers come only from code, never from an LLM. Every computed value is a domain-layer pure function, tested first against hand-checked expected values (never values obtained by running the code).
- Every Signal has exactly one Signal Category (1–7, validated by code) and at least one Citation. The category fixes recipient and channel: 3 = systemic overspend (Workstream burn > 15%), DM only; 4 = Scope Creep / CR Candidates; 5 = Risk Scores, RAG Status, RAID (advisory, never sets status); 7 = data quality (defects, unlinked contingency drawdowns, suspected injection), flag only, never corrects source data. Categories 3–6 never go to a Tech Lead.
- Signals are about Work Items, Workstreams, Milestones, Assumptions, Dependencies and utterances, never about a person. No anchor type may be a person or owner ID (G-1). Person names in free text are checked later by the verification gate (Epic 3).
- Graceful degradation: a missing, failing or malformed source must not crash the run. The Run Report shows a data-gap notice naming the source, the quarantined record count and the sections affected.
- Validate at the boundary: source records and config are parsed into Pydantic models. Invalid records are quarantined and counted, never dropped silently. Seeded business defects are valid records, not schema errors.
- Everything configurable is per-Program config, nothing hard-coded: Workstreams, sources, thresholds (Workstream burn 15%, overrun 1.5×), risk bands (1–3 Low, 4–9 Medium, 10–12 Elevated, 15–16 High, 20–25 Critical), the any-5 → at least High rule, impact-anchor thresholds, EV crediting rule (default 0/100), model roles.
- Finance figures must match hand-checked values and the answer key's independently computed values within the eval-config tolerance (default 0.01 currency units, 0.1 percentage points).
- Seeded defect checks must find every seeded defect of their type with no false positive on the development seed.
- The Run Report is for the DM only, opens offline with no external URL, carries a visible "Synthetic data, fictional company" label, and may show internal financials.
- Quality bar per story: TDD (each acceptance criterion has a test seen failing first), ruff, mypy strict and pytest pass, coverage domain ≥ 95% and overall ≥ 85%, no secrets or real data, plain-language owner walkthrough, build-log entry.

## Technical Decisions

- **Layering:** shared schemas (Program config, Signal, fact-ID namespace, audience rule) live in `delivery_contracts`. Calculations, banding, link function and checks live in `delivery_copilot.domain` (imports only `delivery_contracts`). The pipeline lives in `application` and uses ports only (SourcePort, StatePort, RunStorePort, ArtifactPort, Clock). Only `bootstrap` constructs adapters. Import-linter enforces this in CI.
- **Weekly Run pipeline (code part):** load snapshot via the SourcePort MCP client adapter → compute Fact Registry → code-detected Signals → link → render → write run. Analyst steps are added in Epic 3. The optional preset request is stored with the run record and not interpreted yet.
- **Config:** one TOML file per Program, read with `tomllib`, validated by a single schema. An invalid config fails with a message naming the field, before any data is read.
- **Fact Registry:** built per run. Each fact has a dotted lowercase ID from the `delivery_contracts` namespace (e.g. `margin_vs_plan.program`), a `Decimal` value, unit, audience (`internal` or `client_safe`) and source references. Audience comes from one rule keyed by fact namespace: margin, rate card, cost and Actual Cost, utilisation, contingency, CV, CPI, EAC and ETC are `internal`. One domain resolver formats facts for every renderer. Rounding happens only at rendering.
- **Formulas:** EAC by the CPI method; forecast margin = contract value − EAC cost. EVM set: PV, EV, AC, CV, SV, CPI, SPI, EAC, ETC per Program and Workstream. Earned Schedule SV(t) and SPI(t) by Lipke's method (whole weeks where cumulative PV ≤ EV plus a linear fraction of the next week), cited in the docstring. Schedule Signals use SV(t)/SPI(t). VAC, TCPI and burn extrapolation are Phase 2: do not build them.
- **Signal model:** fields are one category, anchors (Work Item, Workstream, Milestone, Assumption, Dependency, utterance IDs), Citations (a Work Item ID, an utterance ID with its Speaker ID, or a fact ID), week, level, and a `signal_id` that only code assigns. A Signal without a Citation fails validation.
- **Link function:** two Signals link only if they have the same category and at least one shared specific anchor (Work Item, Milestone, Assumption, Dependency, utterance). A shared Workstream anchor links them only when neither Signal has a specific anchor (owner decision D2). The same function de-duplicates within a run, gives cross-week continuity (linked = ongoing with anchors accumulated, unlinked = new, open and not linked = closed) and is the eval matcher (same category + week no later than the run week). Detection week = week of the first Signal in a linked chain.
- **Risk banding:** Risk Score = likelihood × impact, banded from config. Ranges of likelihood or impact give score and level ranges, marked "DM to decide" when they cross a band boundary. Evidence strength is computed by code (count of independent Citations, source types, corroborate vs contradict), never an LLM confidence percentage.
- **Defect rules:** duplicate = same normalised title and acceptance criteria within one Workstream; plus no Estimate, due date already past at creation, hours booked after close. Each becomes a category 7 Signal anchored to the Work Item IDs. Wrong-Work-Item hours need judgment and are left to Epic 3.
- **State:** one SQLite DB per state scope (Program in normal use; fresh per seed and eval repeat) behind StatePort, WAL mode, numbered plain-SQL migrations, no ORM. Append-only: StatePort has no update or delete operations, and SQLite triggers make UPDATE/DELETE fail. "Last week" = latest run record with status `final` in the same scope.
- **Run folder:** `runs/<program>/<week>-<timestamp>/`, `run_id` from the injected Clock, RunStorePort the only writer. Drafts in `review/`. Finalisation writes immutable `final/` (Fact Registry, Signals, Run Report, manifest with hashes) and deletes `review/`. Pack checks at finalisation come in Epic 5.
- **Rendering:** Jinja2 with autoescape. Source text is escaped and never evaluated as a template. Each section is its own template partial so stories can add sections in parallel.
- **Conventions:** PRD glossary names in code; `Decimal` money; timezone-aware datetimes from the Clock; no wall clock or global randomness outside adapters; specific exception classes; source failures become data-gap entries, not exceptions reaching the user.

## UX & Interaction Patterns

- CLI: `copilot run --program <id> --week <n> [--request "<preset>"]` and `copilot finalise --run <run_id>`. An unknown Program or out-of-range week fails with a clear message and creates no run folder. Finalising a second run for an already-final week is refused, naming the existing final run.
- Run Report (`review/run-report.html`): shows Program, week, run ID, the synthetic-data label and "for the DM only". Sections: finance (every figure linked to its source references), EVM, contingency (each drawdown with its linked Work Item, Risk or Dependency; unlinked shown as data gap), RAID, data defects, reopened Work Items, data-gap notice. "Unowned problems" and "client-caused delays" are present but show "Phase 2: not collected yet". Signals are labelled new / ongoing / closed, with trends against the last final week. With no previous final week the report says so and shows no trends, without error. The tone is dry and factual.

## Cross-Story Dependencies

- Depends on Epic 1: `delivery_contracts` source schemas and answer-key schema, the generated Program data, and the read-only MCP server (the only data path).
- 2.3 needs only `delivery_contracts` and ships before any agent output exists. Its Signal model and link function are used by 2.4, 2.6, 2.7, 2.8 (raising Signals), 2.9 (continuity), Epic 3 (analyst merge) and Epic 4 (eval matcher).
- 2.1 → 2.2 → {2.4, 2.5, 2.6, 2.7, 2.8 in parallel, each adding its own domain functions and Run Report partial} → 2.9 (needs all facts).
- 2.4 introduces the Fact Registry that 2.5 and 2.6 register into. Later, Epic 5's client-safe check depends on fact audience.
- Effective state with Overrides (Epic 5) and analyst Signals (Epic 3) will render through the same Run Report and the same link function.
