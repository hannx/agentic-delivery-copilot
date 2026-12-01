# Epic 3 Context: AI analysts raise cited, verified Signals

<!-- Generated from planning artifacts. Regenerate with compile-epic-context if planning docs change. -->

## Goal

Add the LLM layer to the code-only Weekly Run from Epic 2. Risk, Finance and Scope Analysts read the week's text and facts in parallel and return structured, cited Signals; code merges and links them; a verification gate checks every Claim before the Delivery Manager (DM) sees it. Every agent call is bounded by a tool allow-list, a write guard, a spend cap, marked untrusted input and redacted tracing. The epic makes the copilot genuinely agentic while keeping two promises: an LLM never produces a number, and no unchecked output reaches the DM.

## Stories

- Story 3.1: Model access through LLMPort with a locked-down agent runtime
- Story 3.2: Guarded agent calls: allow-list, write guard, spend cap and Error Log
- Story 3.3: Traces and logs without personal data or secrets
- Story 3.4: Source text marked as untrusted, with injection flags
- Story 3.5: Risk Analyst with the RAID Skill
- Story 3.6: Finance Analyst explains the numbers without writing any
- Story 3.7: Scope Analyst proposes CR Candidates
- Story 3.8: Analysts run in parallel and their Signals are merged
- Story 3.9: Verification gate with revise-then-unverified
- Story 3.10: Citation support verifier for non-quote Claims

## Requirements & Constraints

- **Numbers from code only.** Agents refer to quantities only as `[[fact:<id>]]` tokens; literal digits are allowed only in Work Item IDs, verbatim quotes and 1–5 enum fields. Risk Score, banding, the any-5 rule and evidence strength are computed by code. No schema has a confidence-percentage field.
- **Signals:** exactly one Signal Category (validated by code), at least one Citation, never name or evaluate a person (refer to roles, G-1). Categories 3–6 never go to a Tech Lead. Category 4 = Scope Creep / CR Candidates, 5 = Risk Scores, RAG and RAID, 7 = data quality and suspected injection (flag only).
- **Basis label on every statement** (Signal reason, RAID reason, explanation), in the analyst output schema shared by all three analysts: `fact` (in a cited source or code-computed fact), `inference` (own conclusion from cited evidence) or `hypothesis` (not yet supported). `fact` without a Citation fails validation; the Run Report shows the label.
- **Risk Analyst:** proposes RAID entries, likelihood and impact (1–5) each naming the written anchor applied, RAG Status per Workstream and milestone, and Signals for Assumptions contradicted by evidence or blocked critical-path Dependencies. Where code computes impact from data, the analyst's impact counts only if it argues higher, and both values plus the reason are kept. Ambiguous evidence may give a range plus the evidence that would settle it; a score range crossing a band boundary is "DM to decide". Every Critical Risk becomes a proposed Escalation. The owner approves anchor texts and impact thresholds.
- **Finance Analyst:** explains drivers of margin, burn, EVM and contingency; proposes hours logged on the wrong open Work Item as category 7 Signals.
- **Scope Analyst:** category 4 Signals and CR Candidates with source type (phrase, contradiction, reopened); for reopened Work Items judges only whether the change is outside acceptance criteria or requirements; never labels anything a Change Request.
- **Inputs are selected by code per role** (facts, relevant Work Items, Transcript excerpts, Assumptions, Dependencies), never the whole snapshot.
- **Guardrails:** per-agent tool allow-list (violations blocked and logged); no tool can send email, post to client channels or reach Stakeholders; writes only inside the current run folder, `evals/` and the answer key unreachable; per-run spend cap and per-agent turn limits, stopping gracefully with the Run Report naming what is incomplete and budget, tokens and cost recorded.
- **Untrusted input:** all Transcript and Work Item text is wrapped as marked, delimited data, and prompts say marked text is data. Keyword-style injections are flagged by code as category 7 Signals plus `injection_suspected` Error Log entries; analyst schemas have a field for injections code missed.
- **Verification:** Citations must exist; quotes must match the cited utterance and Speaker ID word for word (the Tax API misattribution fixture must fail); no literal numbers or unknown fact IDs; no names from the fictional name pools. A failing Claim returns to its agent at most twice, then reaches the Run Report marked unverified with the reason, never silently dropped. Non-quote, non-number Claims get a support verdict from a cheap model, shown as provisional until agreement with 20–30 author-labelled pairs is measured.
- **RAG with missing data:** if a data gap or failed analysis affects what a RAG Status depends on, code sets it to "Cannot assess" naming the gap, never Green.
- **Run envelope:** real dev-seed run 5–15 minutes; duration and cost recorded, cost from traces. If one analyst fails, others' Signals are kept with a data-gap notice. An optional `--request` reaches every analyst as a delimited DM instruction, separate from source text. Run Report tone is dry and factual.
- **Privacy:** fictional names, emails, phone numbers and credential-shaped strings are redacted from traces and logs before leaving the process.
- **Prompt leakage:** CI fails if a prompt or Skill file contains a storyline-specific string from either answer key (names, Work Item IDs, figures), naming file and string.

## Technical Decisions

- **Fixed pipeline:** load and mark → compute facts and code Signals → three analysts as parallel, independent Agent SDK `query()` calls → merge and link → verification gate (with support verifier). No agent can skip or reorder a step.
- **LLMPort** is the only path to a model: real (exact-pinned `claude-agent-sdk` 0.2.x), fake (canned structured outputs) and recording/replay keyed by role plus input hash; a replay miss raises an error naming the role. Unit tests make no network calls and fail if a real API key is read.
- **Runtime boundary per call:** explicit system prompt, `setting_sources` empty, built-in file/shell/web tools disabled, only allow-listed in-process tools (wrapping SourcePort, Fact Registry, deterministic queries), model and effort from config, Pydantic structured output. Agents never touch the MCP server directly; Skills load only from `delivery_copilot/agents/`.
- **Models per role in config:** analysts `claude-sonnet-5-5`, support verifier `claude-haiku-5-5`. Thinking is never disabled; effort is the cost lever.
- **Checks:** each is one pure domain function returning `CheckResult`, enforced where it can fire — SDK hooks (allow-list, write guard, budget backstop), adapters (source marking and injection flags, redaction), the gate in `application` (Citations, Speaker ID, G-1, `no_literal_numbers`, fact IDs, support). Reuse, never reimplement.
- **Error Log:** one model in `delivery_contracts` (fixed error-type enum, run ID, source refs, found-by, caught-by-check vs person), appended through StatePort; every failed check writes one entry.
- **Signal identity:** code assigns `signal_id`; the Epic 2 link function merges cross-analyst duplicates and continues Signals across weeks. A Risk's category 5 Signal uses the Risk ID as `signal_id`; a CR Candidate's category 4 Signal uses the CR Candidate ID (Overrides target these).
- **Prompts and Skills are versioned files** under `delivery_copilot/agents/`, including the RAID rubric Skill with the 5×5 matrix and a written anchor per level. Risk bands and impact-anchor thresholds live in Program config.
- **Tracing:** Langfuse adapter behind TracePort traces agent calls, tool calls, hook decisions and revisions with tokens and cost; tests use a fake TracePort.

## Cross-Story Dependencies

- **From Epic 1:** read-only MCP server, fictional name pools, Transcript fixtures with Speaker IDs, injections and the misattribution trap.
- **From Epic 2:** Fact Registry; Signal model and link function; Risk Score banding (Story 2.7); reopened Work Items (2.8); run history (2.9); Program config and `--request` (2.1); Run Report and data-gap notices (2.2).
- **Within Epic 3:** 3.1 and 3.2 precede all analyst stories; 3.3 and 3.4 wrap all agent I/O; 3.5 defines the shared analyst output schema reused by 3.6 and 3.7; checks from 3.6 are reused by the gate in 3.9; 3.8 needs 3.5–3.7; 3.10 feeds the 3.9 revise loop.
- **Feeds later epics:** Epic 4 scores missed-injection reports and detection; Epic 5 reuses the gate and Overrides target Risk and CR Candidate IDs; Epic 6 reuses LLMPort and the gate; Epic 7 uses recorded runs for offline replay.
