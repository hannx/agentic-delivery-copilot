# Epic 6 Context: The DM asks Follow-up questions

<!-- Generated from planning artifacts. Regenerate with compile-epic-context if planning docs change. -->

## Goal

During review of a week, the Delivery Manager (DM) asks a specific question from the CLI (the UJ-1 example: "which 20% of SKUs block 80% of UAT scenarios?") and gets a cited answer against the same week's data without re-running the Weekly Run. An orchestrator agent picks SDK subagents and deterministic query tools to answer it; all aggregations and rankings are computed by code and registered as facts, the answer passes the same verification gate as analyst output, and it is attached to the Weekly Run it belongs to. The epic also makes the Agent SDK's subagent mechanism visible in the project. It is second in the scope-cut order and can be dropped without affecting Epics 1–5.

## Stories

- Story 6.1: Deterministic query tools that register their results as facts
- Story 6.2: Follow-up orchestrator with SDK subagents
- Story 6.3: Follow-up eval case

## Requirements & Constraints

- **Numbers come from code, never from the LLM.** Aggregations and rankings (e.g. the 20/80 SKU ranking) are computed by in-process query tools; the LLM only chooses the query and explains the result.
- **Query tool results become facts.** Every computed value a query tool returns is registered as a new fact in the run's Fact Registry, with source references. Results must match hand-checked fixtures written before the code.
- **UJ-1 Pareto SKU set** (the expected answer, already defined by the generator and stored in the answer key): rank SKUs by the number of UAT scenarios they are the *primary* blocker of (each blocked scenario has exactly one primary blocking SKU), break ties by SKU ID, and take SKUs in order until the cumulative share reaches 80%. On the development seed the SKU ranking tool must reproduce exactly that set.
- Example query tools: SKUs ranked by blocked UAT scenarios with cumulative share; hours by Work Item and cause category within a Workstream; Work Items blocked by a Dependency.
- **Follow-up Run:** started from the CLI against an existing run; does not repeat the Weekly Run; every Claim in the answer carries a Citation; the question, answer and new facts are attached to their Weekly Run in state and in the run folder; a Follow-up Run Report page is written.
- **Finalised runs are immutable:** a Follow-up on a finalised run writes to a separate Follow-up folder linked to the run in state; `final/` is never modified.
- **Same guardrails as the analysts:** runtime boundary, tool allow-lists, spend cap and turn limits, tracing with PII/secret redaction, Error Log entries for failed checks.
- **Eval:** the Follow-up case runs once on the development seed; code compares the answer's SKU set with the answer key (pass/fail), reports whether every Claim was cited, and the result and trace link appear in the eval report. Only Follow-up Runs and rule ablations need extra (paid) runs, so keep it to one run per case.

## Technical Decisions

- **Run paradigm:** the Weekly Run is a fixed code pipeline; the Follow-up Run is the one place with a free-running orchestrator agent, which chooses SDK subagents defined as `AgentDefinition`s and the in-process deterministic tools itself. Questions are open by nature and must not be hard-coded.
- **Models per role via config and LLMPort:** Follow-up orchestrator on `claude-opus-5-5`; reader subagents (e.g. Transcript reader, Work Item reader) on `claude-sonnet-5-5`; thinking never disabled, effort is the cost lever, a per-run spend cap applies.
- **Fact Registry:** fact IDs are dotted lowercase in the `delivery_contracts` fact namespace, values are `Decimal` (money) with a unit, an audience (`internal` or `client_safe`, from the namespace rule) and source references. Agents write quantities only as `[[fact:<id>]]` tokens; literal digits are allowed only in Work Item IDs, verbatim quotes and structured enum fields. One domain resolver fills in values for the CLI and every renderer; agent and source text is always escaped, never templated.
- **Runtime boundary:** agents get only explicitly allow-listed in-process tools that wrap SourcePort, the Fact Registry and deterministic queries; no file, shell or web tools; agents never talk to the source MCP server directly; explicit system prompt, `setting_sources` empty, Skills only from the project's `agents/` folder. The answer key lives under `evals/` and is unreachable from product code.
- **Layering:** query calculations are pure domain functions (no I/O); data is read only through SourcePort; `application` reaches the outside only via ports; only `bootstrap` constructs adapters (enforced by import-linter).
- **Verification gate** (in `application`) checks the Follow-up answer like any LLM output reaching the DM: Citation existence and support, Speaker IDs, number check, placeholders; revise at most twice, then mark unverified; every failure writes an Error Log entry.
- **Structured output:** the orchestrator's answer is a Pydantic model via SDK structured output; inbound CLI input is validated into a typed command handled by one application handler.
- **State and run folders:** state is append-only SQLite behind StatePort; run outputs only via RunStorePort under `runs/<program>/<run_id>/`; drafts in `review/` while in review.
- **Determinism:** Clock and seeded randomness are injected; tests never call a real LLM (LLMPort is faked).

## UX & Interaction Patterns

- CLI: `copilot ask --run <run_id> "<question>"`. The checked answer is printed in the CLI with fact values filled in by the resolver; unverified Claims are shown as such with a reason, never silently dropped.
- The Follow-up Run Report is a self-contained offline HTML page for the DM only, with every figure linking to its Citation and the "Synthetic data, fictional company" label.

## Cross-Story Dependencies

- 6.1 builds on the Fact Registry (Epic 2), SourcePort/MCP data and the SKU-to-UAT context data plus answer key (Epic 1).
- 6.2 depends on 6.1's tools and on Epic 3's LLMPort, hooks (allow-list, write guard, budget), tracing, source marking and verification gate; on Epic 2/5's run lifecycle (review vs finalised `final/`).
- 6.3 depends on 6.2 and on the Epic 4 eval runner and eval report generator.
