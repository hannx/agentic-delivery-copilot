---
title: 'Story 6.1: Deterministic query tools that register their results as facts'
type: 'feature'
created: '2026-12-01'
status: 'done'
baseline_revision: 'fd8c76f7ff61080415ee317e60f449550005e441'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/docs/adding-facts-and-signal-checks.md'
warnings: ['oversized']
deferred:
  - summary: >-
      No test runs a query tool through the SDK's in-process MCP server with a session bound, so the claim that tool handlers inherit the ContextVar set by bind_query_session is unproven.
    evidence: |-
      Every test calls SdkMcpTool.handler directly inside the with block. If the SDK started the server task before the bind, every call would return "no Weekly Run is open for questions". Story 6.2 binds the session around the orchestrator call and should test one tool call through the adapter end to end with a faked model.
    location: >-
      src/delivery_copilot/agents/query_tools.py
    severity: medium (unverified)
  - summary: >-
      Query results do not say when the week had quarantined records or data gaps, so a Follow-up answer could rest on partial data without saying so.
    evidence: |-
      QuerySession reads only valid records; WeekSnapshot.gaps and quarantined counts are not in any result model (NFR-4, NFR-5). Story 6.2 should pass the run's data-gap notice to the orchestrator or add it to the answer.
    location: >-
      src/delivery_copilot/domain/query_session.py
    severity: medium
  - summary: >-
      The query session assumes the week passed the ID-collision check; a Follow-up that reloads the week without it could double-count records that share an ID.
    evidence: |-
      domain/id_collisions.py stops the Weekly Run on duplicate IDs before compute, so a run in review has none. Story 6.2 should run the same check on any snapshot it loads for a Follow-up.
    location: >-
      src/delivery_copilot/domain/query_session.py
    severity: medium (unverified)
---

<intent-contract>

## Intent

**Problem:** A Follow-up answer (FR-10, UJ-1) needs aggregations and rankings over the week's data, but no code computes them, so a model would have to produce the numbers, which G-8 and AD-5 forbid.

**Approach:** Pure domain query functions (SKU Pareto ranking, hours by Work Item in a Workstream, Work Items blocked by a Dependency), a query session that runs them over a loaded `WeekSnapshot`, registers every number as a fact in the run's Fact Registry with source references and returns a structured result naming those fact IDs, and three in-process SDK tools in `PRODUCT_TOOLS` that call the session bound to the current run.

## Boundaries & Constraints

**Always:**
- Every number in a tool result is a registered fact; the result carries the fact ID and the value text from `format_value` (rounded only there). IDs (SKU, Work Item, Dependency, scenario) are plain strings.
- Pareto rule = Story 1.5: rank SKUs by count of blocked scenarios they are primary blocker of (desc), ties by SKU ID (asc); take in order until `covered * 100 >= total * 80`; integer arithmetic decides membership. Blocked = non-empty `blocking_sku_ids`. Cumulative share = `Decimal(covered) / Decimal(total)`, unrounded, unit percent.
- A new `FactUnit.COUNT` (whole numbers, shown as an integer) for counts.
- New namespaces, one line each in `FACT_NAMESPACES`, documented in the namespaces table: client-safe `uat_blocked_scenarios`, `sku_count`, `sku_blocked_scenarios`, `sku_cumulative_share`, `pareto_sku_count`, `pareto_sku_share`, `pareto_scenario_share`, `dependency_work_items`, `dependency_critical_work_items`; internal `work_item_logged_hours`, `work_item_estimate_hours`, `workstream_logged_hours`.
- Calling a tool twice registers nothing new: a fact ID already registered with the same value, unit and sources is reused; a different value for the same ID raises `FactRegistryError` (programming error).
- A missing dataset, an unknown Workstream or Dependency ID, or a blocked scenario without a primary blocker gives a `QueryError` with a fixed, readable reason (no source text); the tool returns it as an error result and registers nothing.
- Tool names and descriptions pass `check_tool_is_internal` (avoid words such as "share", "DM", "send").

**Never:**
- No orchestrator, CLI command, role config or prompt (Story 6.2); no eval case (6.3); no Run Report section.
- No import of `mcp_delivery_data` from `delivery_copilot`; no float; no `datetime.now()`.
- No cause-category breakdown of hours: the data has no cause field, and splitting hours by cause from descriptions is a judgment for 6.2's Work Item reader.
- No edits to `sprint-status.yaml`; registry and namespace edits stay one-line additions.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Pareto, hand example | primary counts A=5, B=3, C=1, D=1 (10 blocked) | rows A(5, 50%), B(3, 80%), C(1, 90%), D(1, 100%); Pareto (A, B) | none |
| Pareto tie | B=2, A=2, C=1 (5 blocked) | order A, B, C; Pareto (A, B) (80%) | none |
| Unblocked scenarios | scenarios with no blocking SKU | ignored in counts and total | none |
| Nothing blocked | every scenario unblocked | empty ranking, total 0, Pareto empty; no share facts | none |
| Blocked, no primary | blocking SKUs but primary None | — | `QueryError` |
| Pareto SKU share | 40 SKUs, Pareto of 8 | `pareto_sku_count`=8, `sku_count`=40, `pareto_sku_share`=0.2 | none |
| Hours, hand example | WS-A items: X logged 3+4.5 (est 10), Y logged 2 (no est); WS-B item Z | X 7.5 (est 10), Y 2.0; total 9.5; Z excluded; no estimate fact for Y | none |
| Hours, later week | an entry with week > snapshot week | not counted | none |
| Unknown Workstream | ID not in `work_items` nor `workstreams` | — | `QueryError` |
| Dependency | DEP-1 links WI-1 (critical, Blocked), WI-2; WI-3 lists DEP-1 in `dependency_ids` | Work Items WI-1, WI-2, WI-3 (union, sorted) with latest status and critical flag; counts 3 and 1 | none |
| No Dependency ID | omitted | every Dependency with status Blocked, by ID | none |
| Repeat call | same tool twice | same facts, registry size unchanged | none |
| Missing dataset | `skus` not loaded | — | `QueryError` naming the dataset |

</intent-contract>

## Code Map

- `src/delivery_contracts/facts.py` -- `FactUnit` (add `COUNT`), `FACT_NAMESPACES` (one line per new namespace), `Fact`, `FactRegistry`, `fact_id` (slugs `SKU-11526` → `sku_11526`).
- `src/delivery_copilot/domain/facts.py` -- `QUANTUM`/`_text`/`format_value`: add count (quantum 1, plain integer text).
- `src/delivery_copilot/domain/compute.py:38` -- `ComputeInputs.records` pattern for reading datasets; `FactComputationError` in `domain/errors.py`.
- `src/delivery_contracts/context.py` -- `UatScenario`, `Sku`, `Dependency`, `DependencyStatus`; `work_items.py` -- `WorkItem.logged_hours`, `estimate_hours`, `status_history`, `dependency_ids`, `on_critical_path`.
- `src/mcp_delivery_data/master_data.py:289` -- generator's `pareto_skus` (read-only reference; never imported by the copilot).
- `src/delivery_copilot/agents/toolbox.py` -- `PRODUCT_TOOLS`; one-line addition.
- `src/delivery_copilot/adapters/llm_claude_sdk.py:133,270` -- tools are traced and checked with `check_tool_is_internal`; handlers take a dict and return `{"content": [...]}`.
- `tests/delivery_copilot/application/test_raid_answer_key.py` -- pattern for loading seed 42 through `McpSource` + `create_server` and reading the answer key JSON.
- `evals/answer_keys/42/answer_key.json` -- `follow_up.pareto_sku_ids` (8 SKUs).

## Tasks & Acceptance

**Execution:**
- `tests/delivery_copilot/domain/test_queries.py` -- hand-checked fixtures from the matrix, written first and seen failing.
- `src/delivery_copilot/domain/queries.py` -- pure functions `rank_skus_by_blocked_scenarios`, `hours_by_work_item`, `work_items_blocked_by_dependency`, `PARETO_CUTOFF_PERCENT = 80`, `QueryError`.
- `tests/delivery_copilot/domain/test_query_session.py` + `src/delivery_copilot/domain/query_session.py` -- `QuerySession(snapshot, registry)` with one method per query: builds facts (sources: dataset + record IDs; Workstream narrowing), registers or reuses them, returns Pydantic result models whose numbers are `FactValue(fact_id, text)`.
- `src/delivery_contracts/facts.py`, `src/delivery_copilot/domain/facts.py` -- count unit and namespaces, with tests in the existing `test_facts.py` files.
- `tests/delivery_copilot/agents/test_query_tools.py` + `src/delivery_copilot/agents/query_tools.py` -- `QUERY_TOOLS` (`rank_skus_by_blocked_uat_scenarios`, `hours_by_work_item`, `work_items_blocked_by_dependency`), `bind_query_session` context manager (ContextVar); handler returns the result as JSON text, or `is_error` with the reason when no session is bound, an argument is invalid or a `QueryError` occurs.
- `src/delivery_copilot/agents/toolbox.py` -- `PRODUCT_TOOLS` includes `QUERY_TOOLS`.
- `tests/delivery_copilot/application/test_follow_up_answer_key.py` -- seed 42 through the real MCP source; ranking tool's Pareto set equals the answer key.
- `docs/adding-facts-and-signal-checks.md` -- namespaces table rows and a short "Query tools" section; `deferred-work.md` -- cause categories.

**Acceptance Criteria:**
- Given a bound session over a week, when any query tool runs, then it returns structured JSON whose every number names a registered fact with source references, and the values match the hand-checked fixtures.
- Given the development seed (42), when the SKU ranking tool runs on any week, then its Pareto SKU set equals `follow_up.pareto_sku_ids` in the answer key, in order.
- Given `PRODUCT_TOOLS`, then every tool passes the outbound check and names are unique.

## Design Notes

Tools are static `SdkMcpTool`s (as Story 3.2's registry expects), so per-run data comes from a `ContextVar` that Story 6.2 sets around the orchestrator call with `bind_query_session(session)`. The SDK runs in-process tool handlers in tasks started inside the call, which inherit the context; a handler with no bound session returns an error result, never raises.

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports` -- expected: clean.
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- expected: all pass, coverage thresholds hold.

## Auto Run Result

**Summary:** Code now answers the Follow-up questions' arithmetic. Three pure queries (`domain/queries.py`): SKUs ranked by the blocked UAT scenarios they are primary blocker of, with the cumulative share and the 80% Pareto set; hours by Work Item in a Workstream up to the week; Work Items linked to a Dependency (or to every Blocked one). `QuerySession` (`domain/query_session.py`) runs them on a loaded week, registers every number as a fact (new `count` unit, 12 new namespaces) with sources and derived-from links, and returns results whose numbers are fact IDs with their shown text. Three in-process tools (`agents/query_tools.py`) wrap the session and are in `PRODUCT_TOOLS`; Story 6.2 binds the run's session with `bind_query_session`. On seed 42 the ranking tool's Pareto set equals the answer key in every week (8 of 40 SKUs, 80.4% of 51 blocked scenarios).

**Files:**
- `src/delivery_contracts/facts.py` -- `FactUnit.COUNT` and the Story 6.1 namespaces.
- `src/delivery_copilot/domain/facts.py` -- counts shown as whole numbers.
- `src/delivery_copilot/domain/queries.py` -- the pure queries and `QueryError`.
- `src/delivery_copilot/domain/query_session.py` -- facts, registration (reuse, all or nothing) and result models.
- `src/delivery_copilot/agents/query_tools.py`, `agents/toolbox.py` -- the three SDK tools and their registration.
- Tests: `test_queries.py`, `test_query_session.py`, `test_query_tools.py`, `test_follow_up_answer_key.py`, additions to both `test_facts.py`, `test_no_outbound_tools.py`.
- `docs/adding-facts-and-signal-checks.md`, `deferred-work.md`, `epic-6-context.md`.

**Review:** 32 findings. Patched 13 rows (6 roots: fact-ID ValueError, batch atomicity, Pareto SKU percentage over 100%, missing derived_from, Dependency wording, collision tests) — medium 7, low 6. Deferred 6 rows as 3 frontmatter items: SDK round-trip of the bound session, data gaps in results, ID-collision check for Follow-up snapshots. Rejected 13 (4 false, 3 intent notes, 6 others), each with its reason in the triage log.

**Follow-up review recommendation:** false. No high was patched; the medium patches are local and covered by new tests. The one named unverified risk (ContextVar through the SDK) is deferred to Story 6.2, where it can first be exercised.

**Verification:** `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`, `uv run lint-imports` (11 contracts kept), `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest`: all pass, 2826 tests, coverage 99.40%. Matrix audit: every I/O row has a passing test.

**Residual risks:** the tools have never run inside a real agent call (6.2); hours are not split by cause category (deferred-work.md).
