# Epic 3 Context: AI analysts raise cited, verified Signals

<!-- Generated from planning artifacts. Regenerate with compile-epic-context if planning docs change. -->

## Goal

Add the LLM layer to the code-only Weekly Run built in Epic 2. Risk, Finance and Scope Analysts read the week's text and facts in parallel and return structured, cited Signals. Code merges and links those Signals, and a verification gate checks every Claim before the Delivery Manager (DM) sees it. Every agent call has a tool allow-list, a write guard, a spend cap, marked untrusted input and redacted tracing. This epic turns the copilot into a real agentic system while keeping two promises: an LLM never produces a number, and no unchecked output reaches the DM.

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

- **Numbers come from code only.** Agents refer to quantities only as `[[fact:<id>]]` tokens. Literal digits are allowed only in Work Item IDs, verbatim quotes and 1–5 enum fields. Risk Score, banding, the any-5 rule and evidence strength are computed by code. Schemas have no confidence-percentage fields.
- **Signals:** each has exactly one Signal Category, validated by code, and at least one Citation. A Signal never names or evaluates a person: people are referred to by role (G-1). Categories 3–6 never go to a Tech Lead.
- **Analyst duties:**
  - The Risk Analyst proposes RAID entries, likelihood and impact with a reason and the anchor it applied, RAG Status per Workstream and milestone, and Escalations (every Critical Risk becomes one). It may return a range when evidence is ambiguous; a range that crosses a band boundary is marked "DM to decide".
  - The Finance Analyst explains drivers of margin, burn, EVM and contingency, and proposes hours logged on the wrong open Work Item as category 7 Signals.
  - The Scope Analyst raises category 4 Signals and CR Candidates with a source type (phrase, contradiction, reopened). It never labels anything a Change Request.
- **Guardrails:**
  - Each agent has a tool allow-list; a call outside it is blocked and logged.
  - No tool can send email, post to client channels or reach Stakeholders.
  - Writes are allowed only inside the current run folder; `evals/` and the answer key are unreachable.
  - Each run has a spend cap and turn limits. At the cap the run stops gracefully, the Run Report says what is incomplete, and budget, tokens and cost are recorded.
- **Untrusted input:** all Transcript and Work Item text is wrapped as marked, delimited data, and prompts say that marked text is data, not instructions. Keyword-style injections are flagged by code as category 7 Signals and Error Log entries (`injection_suspected`). Analyst schemas include a field for injections that code missed.
- **Verification:**
  - Every Claim's Citation must exist, and quotes must match the cited utterance and Speaker ID word for word. The Tax API misattribution fixture must fail.
  - A failing Claim goes back to the agent that wrote it at most 2 times. After that it reaches the Run Report marked unverified, with the reason; it is never silently removed.
  - Non-quote, non-number Claims also get a support verdict from a cheap model. Those verdicts stay "provisional" until agreement with 20–30 author-labelled pairs is measured.
- **Privacy:** names from the committed fictional name pools, emails, phone numbers and credential-shaped strings are redacted from traces and logs before they leave the process.
- **Run envelope:** a real run on the development seed takes 5–15 minutes; duration and cost are recorded, with cost taken from trace data, not estimated. If one analyst fails, the others' Signals are kept and the Run Report shows a data-gap notice. An optional `--request` preset reaches every analyst as a delimited DM instruction, kept separate from source text.
- **Tone:** the Run Report is dry and factual.
- **Prompt leakage:** CI fails if a prompt or Skill file contains a storyline-specific string from either answer key (names, Work Item IDs, figures).

## Technical Decisions

- **Hybrid paradigm:** the Weekly Run is a fixed code pipeline: load and mark → compute facts and code Signals → three analysts as parallel, independent Agent SDK `query()` calls → merge and link → verification gate. No agent can skip or reorder a step.
- **LLMPort** is the only path to a model. It has real (Claude Agent SDK, exact-pinned 0.2.x), fake (canned structured outputs) and recording/replay implementations.
  - Replay is keyed by agent role plus a hash of the call input, so the order in which parallel calls finish does not matter. A replay miss raises an error naming the role.
  - Unit tests make no network calls and fail if a real API key is read.
- **Agent runtime boundary:** every SDK call sets:
  - an explicit system prompt;
  - `setting_sources` empty;
  - built-in file, shell and web tools disabled;
  - only allow-listed in-process tools (wrapping SourcePort, the Fact Registry and deterministic queries);
  - the model and effort from config;
  - a structured output schema (a Pydantic model).

  Agents never connect to the MCP server directly. Skills load only from `delivery_copilot/agents/`, never from the author's `.claude/`.
- **Models per role, in config:** analysts on `claude-sonnet-5-5`; the support verifier on `claude-haiku-5-5`. Thinking is never disabled; effort is the cost lever.
- **Checks:** every check is one pure domain function returning `CheckResult`, enforced where it can fire:
  - SDK hooks: allow-list, write guard, budget backstop;
  - adapters: source marking and injection flagging (SourcePort), redaction (TracePort and the logging filter);
  - the verification gate in `application`: Citations, Speaker ID, G-1, `no_literal_numbers`, fact IDs, support.

  The same functions are reused across stories, never reimplemented.
- **Error Log** (in `delivery_contracts`): one entry model with a fixed error-type enum (e.g. `wrong_citation`, `wrong_speaker`, `unsupported_claim`, `injection_suspected`), run ID, source refs, found-by, and caught-by-check vs caught-by-person. It is written append-only through StatePort, and every failed check writes one entry.
- **Signal identity:** code assigns `signal_id`. The Epic 2 link function merges duplicates across analysts and continues Signals across weeks. A Risk's carrying category 5 Signal uses the Risk ID as `signal_id`; a CR Candidate's carrying category 4 Signal uses the CR Candidate ID.
- **Prompts and Skills are versioned files** under `delivery_copilot/agents/`, including the RAID rubric with the 5×5 matrix and a written anchor for each level.
- **Analyst inputs are selected by code** for each role (facts, relevant Work Items, Transcript excerpts, anchors), never the whole snapshot.
- **Tracing:** the Langfuse adapter sits behind TracePort and traces each agent call, tool call, hook decision and revision with tokens and cost. Tests use a fake TracePort.

## Cross-Story Dependencies

- **Depends on Epic 1:** the read-only MCP server, the committed fictional name pools, and the Transcript fixtures with Speaker IDs, injections and the misattribution trap.
- **Depends on Epic 2:**
  - the Fact Registry;
  - the Signal model and link function;
  - Risk Score banding (Story 2.7);
  - reopened Work Items (Story 2.8);
  - run history and trends (Story 2.9);
  - Program config and the `--request` option (Story 2.1);
  - the Run Report and data-gap notices.
- **Inside this epic:**
  - Story 3.1 (LLMPort, runtime) and Story 3.2 (hooks, Error Log, spend cap) come before every analyst story.
  - Stories 3.3 and 3.4 wrap all agent I/O.
  - The checks from Story 3.6 are reused by the gate in Story 3.9.
  - Story 3.8 needs Stories 3.5–3.7.
  - Story 3.10 feeds the revise loop from Story 3.9.
- **Feeds later epics:** Epic 4 scores missed-injection reports and detection. Epic 5 reuses the gate for the SteerCo Pack and edits. Epic 6 reuses LLMPort and the gate. Epic 7 uses the recording LLMPort for offline demo replay.
