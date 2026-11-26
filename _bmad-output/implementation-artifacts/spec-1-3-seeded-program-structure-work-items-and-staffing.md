---
title: 'Story 1.3: Seeded Program structure, Work Items and staffing'
type: 'feature'
created: '2026-11-26'
status: 'done'
baseline_revision: '6f843aa5005f0529070af88b724e8f3c706b9460'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/_bmad-output/implementation-artifacts/epic-1-context.md'
warnings: ['oversized']
deferred:
  - summary: >-
      Default generator output folder src/mcp_delivery_data/data/ is not git-ignored and not excluded from the wheel.
    evidence: |-
      A plain `python -m mcp_delivery_data.generator --seed 7` leaves untracked JSON under src/. Fix belongs to the coordinator (shared .gitignore) or Story 1.8/1.9, which commits the seed data there.
    location: >-
      src/mcp_delivery_data/generator.py DEFAULT_OUT
    severity: low
  - summary: >-
      Burn reconciliation covers hours only; the cost side (hours x rate card vs budget) needs Story 1.4.
    evidence: |-
      PRD glossary defines Burn with cost at the rate card; the rate card arrives in Story 1.4.
    severity: medium
  - summary: >-
      About 15% of non-critical Work Items slip 1-2 weeks and log hours over their estimate, and re-planned due dates jump straight to the true finish date.
    evidence: |-
      Unplanned overruns may read as Burn Signals that are not in the answer key; Story 1.6 should decide how much background noise the Program keeps and record it.
    location: >-
      src/mcp_delivery_data/work_items.py SLIP_WEIGHTS, slip_known_at
    severity: medium
---

<intent-contract>

## Intent

**Problem:** `mcp_delivery_data` is empty, so no Program exists for the copilot, the MCP server (1.9) or later generator layers (1.4–1.8) to build on (FR-1, FR-2, FR-5, FR-72).

**Approach:** A seeded, layered generator in `mcp_delivery_data` that builds the Program structure (4 Workstreams, 30 fictional people, ~400 Work Items, critical path, milestones, weekly staffing) from a seed, an injected `Clock` and an injected `random.Random`, renders 10 "as known at end of week N" snapshots and writes them as stable JSON. Fictional name pools are a public module (`mcp_delivery_data.name_pools`) that Story 3.3 will reuse for redaction.

## Boundaries & Constraints

**Always:**
- Output records are the Story 1.2 contract models, validated by construction, dumped with `model_dump(mode="json")`: weeks as JSON ints; money, hours and allocation as strings; timezone-aware UTC datetimes.
- Stable JSON: `sort_keys=True`, `indent=2`, trailing newline, each file a list of records sorted by its ID (or `(week, workstream_id, person_id)` for staffing); `program.json` holds one object.
- Snapshot N holds only what was known by the end of week N: `created_at` and every `changed_at` before `week_end(N)`, logged hours and staffing for weeks ≤ N, current dates and milestone forecasts as re-planned by week N.
- No wall clock and no global randomness: the CLI builds a `FixedClock` from `--start-date` (default constant) and `random.Random(seed)`.
- All names, companies and emails come from `name_pools`; emails are `first.last@example.com`.
- Burn reconciles with staffing: for every person and week, hours logged on their Work Items equal `40 × allocation × (5 − absence_days) / 5`.
- `mcp_delivery_data` imports only `delivery_contracts` (AD-2).

**Never:** finance, contingency, Planned Value (1.4); Assumptions, Dependencies, Master Data, SKUs (1.5); storylines, planted data defects or the answer key (1.6); Transcripts (1.7); the MCP server (1.9); Signal types; edits to `sprint-status.yaml`; committing generated data in this story.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Generate | seed 7, fixed clock, out dir | `out/7/week-01 … week-10/` each with program, workstreams, people, work_items, staffing, milestones JSON | none |
| Same seed twice | seed 7 twice | every file byte-identical | none |
| Different seed | seed 7 vs 8 | different people and Work Item IDs; both validate with zero quarantined | none |
| Start date not Monday | clock date Wednesday | Program starts on the next Monday | none |
| Bad CLI input | `--seed abc` or bad date | argparse error, exit code 2, nothing written | argparse message |

</intent-contract>

## Code Map

- `src/delivery_contracts/program.py` -- `Program`, `Workstream`, `Person` (id, display_name, role), `StaffingRecord` (allocation 0–1, absence_days 0–7). Gains optional `email` (pattern-checked) and `company` on `Person` so names, companies and emails are checkable in data; additive, defaults `None`.
- `src/delivery_contracts/work_items.py` -- `WorkItem` (status_history ≥1 in time order; one `WeeklyHours` per (week, person); `on_critical_path` strict bool; `dependency_ids` stays empty until 1.5).
- `src/delivery_contracts/context.py:33` -- `Milestone` (baseline_date, forecast_date; penalty/bonus left `None` for 1.4).
- `src/delivery_contracts/boundary.py` -- `validate_records` used by tests to prove written JSON is schema-valid.
- `pyproject.toml` -- import-linter already forbids `mcp_delivery_data` → `delivery_copilot`/`evals`; no change needed.
- `tests/mcp_delivery_data/` -- empty (`.gitkeep`); new tests go here, unique basenames.

## Tasks & Acceptance

**Execution:**
- `src/delivery_contracts/program.py` + `tests/delivery_contracts/test_program.py` -- add `Person.email` (`^[^@\s]+@[^@\s]+\.[^@\s]+$`) and `Person.company`, both optional -- data must carry checkable emails and companies.
- `src/mcp_delivery_data/name_pools.py` -- public `FIRST_NAMES`, `LAST_NAMES`, `COMPANY_NAMES`, `EMAIL_DOMAIN = "example.com"`, `email_for(first, last)` -- reuse by 3.3 redaction.
- `src/mcp_delivery_data/clock.py` -- `Clock` Protocol (`now() -> datetime`, aware) and `FixedClock`.
- `src/mcp_delivery_data/calendar.py` -- `ProgramCalendar`: start Monday, `week_start(k)`, `week_end(k)` (exclusive, Monday 00:00 UTC after week k), `at(k, weekday, hour)`, `friday(k)`.
- `src/mcp_delivery_data/structure.py` -- Workstreams (fixed four, IDs `WS-FIN`, `WS-SCM`, `WS-INT`, `WS-TST`), 30 people spread over them with roles, weekly staffing (allocation from {1, 0.8, 0.5}, absence 0–5 whole days, mostly 0).
- `src/mcp_delivery_data/work_items.py` -- per-person Work Item plans covering every week 1–10, IDs `<prefix>-<n>` with seeded per-Workstream offsets, hours split so per-person weekly totals equal staffed capacity, slips, critical path flag; `render(plan, week)` gives the `WorkItem` as known at that week.
- `src/mcp_delivery_data/milestones.py` -- five milestones with baseline dates; forecast per week = baseline + largest slip known that week among critical items due on or before it.
- `src/mcp_delivery_data/generator.py` -- `build_program(seed, clock, rng) -> GeneratedProgram`, `snapshot(program, week)`, `write_program(program, out_root) -> Path`, `main(argv)` CLI (`python -m mcp_delivery_data.generator --seed N [--out DIR] [--start-date D]`), default out `src/mcp_delivery_data/data/`.
- `tests/mcp_delivery_data/test_*.py` -- one test file per module, written first.

**Acceptance Criteria:**
- Given seed, clock and rng, when the generator command runs, then 10 snapshot folders exist covering 4 Workstreams, 30 people and 350–450 Work Items in week 10, each Work Item with all FR-2 fields, ≥1 critical-path item per Workstream, milestones with baseline and forecast dates, and staffing for every person and week.
- Given any snapshot N, when a test scans it, then no `created_at`/`changed_at` is at or after `week_end(N)` and no hours/staffing week exceeds N; a later snapshot never loses an earlier record.
- Given two runs with one seed, then files are byte-identical; a second seed gives a different Program that validates with zero quarantined records.
- Given generated data, then every display name is `first last` from the pools, every company is in `COMPANY_NAMES`, every email ends `@example.com`, and nothing matches a denylist of well-known real names and companies; per person-week hours equal capacity, so Burn per Workstream and week equals staffed capacity.

## Spec Change Log

## Review Triage Log

### 2026-11-26 — Review pass
- verdicts: 44 findings — high 0, medium 7, low 30, false 7, maybe-false 0
- findings:
  - `[low]` `[patch]` vgap: milestone forecasts never checked per snapshot week — per-week test added: written forecast equals `forecast(..., week)`.
  - `[low]` `[patch]` vgap: rendered status history checked only for leaks, not completeness — per-week equality test plus "ends Done by week 10" test added.
  - `[low]` `[patch]` edge: negative seed seeds like its absolute value — `--seed` rejects negatives (exit 2), tested.
  - `[low]` `[reject]` edge: seed folder not cleared before writing — same-seed rewrites overwrite every file; stale files need a changed file set; guard adds deletion logic.
  - `[low]` `[reject]` edge: unwritable `--out` gives a traceback — rare local CLI misuse; guard adds complexity.
  - `[low]` `[reject]` edge: start date near date.max overflows — unrealistic input.
  - `[low]` `[reject]` edge: `capacity_hours` negative for 6-7 absence days — generator never draws more than 5; guard only.
  - `[low]` `[reject]` edge: int() truncation of capacity tenths — all allocations give exact tenths; guard only.
  - `[medium]` `[patch]` edge: chained critical slips do not add up in forecasts — grouped with blind 1-2; fixed (see below).
  - `[low]` `[reject]` edge: items due after week 10 — realistic open work at Program end; documented by data.
  - `[low]` `[patch]` edge: email pattern accepts `a@..c` — pattern tightened, case added to contract test.
  - `[false]` `[reject]` edge claim: pydantic import breaks AD-2 — AD-2 covers project packages; lint-imports passes.
  - `[medium]` `[patch]` blind: successor baselines built from predecessor actual end on the critical path — critical-path items get no random slip (1.6 plants slips).
  - `[medium]` `[patch]` blind: forecast uses largest single slip, so every milestone slips in every seed — forecast = later of baseline and latest re-planned due date of critical items; chained test added.
  - `[low]` `[defer]` blind: re-plans jump to the exact finish date — deferred to 1.6 with background-noise decision.
  - `[low]` `[reject]` blind: baseline due after Program end — same as edge row above.
  - `[medium]` `[patch]` blind: estimates unrelated to logged hours — estimate = half the owner's staffed capacity per baseline week; share narrowed to 40-60%; ±20% test added.
  - `[low]` `[reject]` blind: seed and rng can mismatch — AC requires injecting the random source; caller error only.
  - `[low]` `[defer]` blind: default output folder not git-ignored — shared file; deferred to coordinator / 1.8-1.9.
  - `[low]` `[reject]` blind: write_program not atomic — same as edge row above.
  - `[low]` `[reject]` blind: capacity can go negative — same as edge row above.
  - `[low]` `[reject]` blind: silent truncation — same as edge row above.
  - `[medium]` `[patch]` blind: two drifting denylists — one shared denylist fixture in tests/mcp_delivery_data/conftest.py, whole-word match, used for pools, combinations and all generated JSON.
  - `[low]` `[patch]` blind: pool test checks surnames only — grouped with the denylist fix.
  - `[medium]` `[patch]` blind: titles repeat within a Workstream (false duplicates for 1.6 checks) — " (part N)" suffix, uniqueness test added.
  - `[low]` `[patch]` blind: test calls render before its guard — guard moved first.
  - `[low]` `[patch]` blind: default start date test only checks `>=` — now `==`.
  - `[low]` `[patch]` blind: milestones not explicitly sorted — sorted by ID.
  - `[low]` `[reject]` blind: frozen dataclass holds a dict — internal object, never mutated.
  - `[false]` `[reject]` blind: critical path depends on dict order — dict order is insertion order, deterministic; lead is the first role by design.
  - `[low]` `[patch]` blind: cutoff test compares ISO strings and rebuilds per week — parses datetimes, module fixture.
  - `[false]` `[reject]` blind: spec lacks a split plan for `oversized` — fix would edit the spec; the story is one cohesive generator layer.
  - `[low]` `[patch]` intent: generator command never run as a process; byte identity only in-process — subprocess test compares 60 files byte for byte.
  - `[false]` `[reject]` intent: output not committed under src/.../data — epic context says committed data is served by 1.9; layered stories change output; deferred row covers the ignore rule.
  - `[low]` `[patch]` intent: milestone forecasts per week not checked on generated data — same as vgap row 1.
  - `[low]` `[patch]` intent: Burn test uses production formula on both sides — expected capacity computed inline.
  - `[medium]` `[defer]` intent: Burn cost side not reconciled — needs Story 1.4 rate card.
  - `[low]` `[patch]` intent: email local part and Program name not traced to pools — both asserted.
  - `[low]` `[patch]` intent: two denylists, "SAP " trailing space — same as blind denylist row.
  - `[low]` `[patch]` intent: seed 8 program.json and counts unchecked — validated and counted.
  - `[false]` `[reject]` intent: Dependencies and reopenings empty — epics place Dependencies in 1.5 and reopenings in 1.6 storylines.
  - `[low]` `[patch]` intent: records in ID order for milestones by construction only — same as sort row.
  - `[false]` `[reject]` intent: contract edit outside named shared files — additive optional fields the AC needs; no conflict with 2.3.
  - `[false]` `[reject]` intent: work not committed — commit is the finalize step of this run.

## Design Notes

- Clock: the Program starts on the Monday on or after `clock.now().date()`; output depends only on (seed, clock). All times UTC.
- Status path: To Do at `created_at` → In Progress (Monday 09:00 of start week, not before creation) → In Review (Thursday 10:00 of end week) → Done (Friday 16:00 of end week); items ending after week 10 stay In Progress. Reopenings come with 1.6 storylines.
- Slip: some items end 1–2 weeks after baseline; `current_due` moves to the actual Friday from the snapshot of the baseline end week on (when it is visibly late).
- Generated data is not committed here: 1.4–1.7 change the output; the committed seed lands with 1.8/1.9 (deferred).

## Verification

**Commands:**
- `uv run ruff format --check && uv run ruff check && uv run mypy && uv run lint-imports && uv run pytest` -- expected: all pass, coverage ≥ 85%.
- `uv run python -m mcp_delivery_data.generator --seed 7 --out <tmp>` -- expected: `<tmp>/7/week-01..week-10/`.

## Auto Run Result

**Summary:** `mcp_delivery_data` now has a seeded generator. From a seed, an injected `Clock` and an injected `random.Random`, it builds 4 Workstreams, 30 fictional people from three invented companies, about 370-390 Work Items with every FR-2 field, a critical path, five milestones with baseline and weekly forecast dates, and weekly staffing with allocation and absences. It writes 10 "as known at end of week N" snapshots as stable JSON (`python -m mcp_delivery_data.generator --seed N --out DIR`). The fictional name pools are a public module for Story 3.3.

**Files changed:**
- `src/delivery_contracts/program.py` -- `Person` gains optional pattern-checked `email` and `company`.
- `src/mcp_delivery_data/name_pools.py` -- public first-name, last-name and company pools, `example.com` domain, `email_for`.
- `src/mcp_delivery_data/clock.py` -- `Clock` protocol and `FixedClock`.
- `src/mcp_delivery_data/calendar.py` -- `ProgramCalendar` (Monday start, week boundaries, timestamps).
- `src/mcp_delivery_data/structure.py` -- Workstreams, people, weekly staffing, `capacity_hours`.
- `src/mcp_delivery_data/work_items.py` -- Work Item plans, hours equal to capacity, estimates, slips, critical path, `render`.
- `src/mcp_delivery_data/milestones.py` -- milestones and weekly forecasts.
- `src/mcp_delivery_data/generator.py` -- `build_program`, `snapshot`, `write_program`, CLI.
- `tests/delivery_contracts/test_program.py`, `tests/mcp_delivery_data/*` -- tests written first, shared denylist fixture.

**Review findings:** 22 rows patched (6 medium entries, the rest low), 3 deferred (frontmatter `deferred`), 19 rejected with the reasons in the triage log.

**Follow-up review recommendation:** true. Six medium entries were patched. The unverified risk: the critical-path and estimate rework changed generated data shape (critical items never slip, estimates from capacity) and was checked only by the implementer's own new tests, not by a second independent review.

**Verification:** `uv run ruff format --check`, `ruff check`, `mypy` (74 files), `lint-imports` (11 kept), `pytest` (653 passed, coverage 99.87%), domain coverage 100%. Generator command run as a separate process for seed 3 matches in-process output byte for byte.

**Residual risks:** see `deferred`; Person IDs `P-001`…`P-030` are the same for every seed (names differ).

