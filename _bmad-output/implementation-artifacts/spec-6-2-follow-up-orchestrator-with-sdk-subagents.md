---
title: 'Story 6.2: Follow-up orchestrator with SDK subagents'
type: 'feature'
created: '2026-12-02'
status: 'done'
baseline_revision: 'a1ecf84b84103fda69bdff22801c22432b6a3cb1'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/_bmad-output/implementation-artifacts/epic-6-context.md'
warnings: [oversized]
deferred:
  - summary: >-
      AC1's live multi-agent behaviour is untested against the real SDK and CLI.
    evidence: |-
      Subagent delegation, PreToolUse inside subagents (agent_type/agent_id), the Agent tool name and readers reaching the copilot MCP server are only exercised with fakes. One paid copilot ask settles it.
    location: >-
      src/delivery_copilot/adapters/llm_claude_sdk.py
    severity: medium (unverified)
  - summary: >-
      The source-unchanged check compares dataset counts and gaps, not content.
    evidence: |-
      A source that changes values but keeps counts passes; query facts would then mix two versions of the week. Needs a snapshot content hash stored on the run record.
    location: >-
      src/delivery_copilot/domain/followup.py
    severity: medium (unverified)
  - summary: >-
      A Follow-up uses today's Program config, not the run's.
    evidence: |-
      Only the source config is taken from the run record; analyst_inputs caps and roles come from today's config. The record holds config_sha256 but not the config.
    location: >-
      src/delivery_copilot/application/followup.py
    severity: medium (unverified)
  - summary: >-
      The orchestrator prompt lists every fact of the run plus earlier Follow-ups' facts.
    evidence: |-
      Size not measured on a real run; NFR-7 suggests selecting relevant facts.
    location: >-
      src/delivery_copilot/domain/followup.py render_followup_inputs
    severity: medium (unverified)
  - summary: >-
      Each Follow-up Run has its own full spend cap; there is no cumulative cap per Weekly Run.
    evidence: |-
      run_agent_steps reads spend from the Follow-up's own tracer. A cumulative cap is a product decision.
    location: >-
      src/delivery_copilot/application/followup.py
    severity: medium (unverified)
---

<intent-contract>

## Intent

**Problem:** The DM can only learn about a week by reading its Run Report; she cannot ask a question about it (UJ-1: "which 20% of SKUs block 80% of UAT scenarios?") without starting a new Weekly Run (FR-10, FR-71, AD-1).

**Approach:** `copilot ask --run <run_id> "<question>"` starts a Follow-up Run on the stored week: an orchestrator (Opus 5.5) with the Story 6.1 query tools and two SDK `AgentDefinition` subagents on Sonnet 5.5 (Transcript reader, Work Item reader) answers in a structured `FollowupAnswer`; the answer goes through the Story 3.9 verification gate, is printed with fact values resolved by code, recorded append-only in state with its new facts, and written as a Follow-up Run Report in its own folder `runs/<program>/<run_id>/followups/<followup_id>/`.

## Boundaries & Constraints

**Always:**
- Same runtime boundary as Epic 3: `ClaudeSdkLLM` (explicit system prompt, `setting_sources=[]`, no built-in tools except `Agent` for the orchestrator), guard hook allow-lists per role and per subagent, turn limit, the run's spend cap (`run_budget`) checked before the call and before each revision round, tracing through the run tracer, Error Log entries for every failed check.
- Numbers only as `[[fact:<id>]]` tokens; every Claim of the answer has at least one Citation; the gate's revise-then-unverified loop (max 2 revisions) applies; unverified Claims are shown with their reason, never dropped.
- The week is read again through SourcePort with the run's effective source config; the Fact Registry is the run's stored facts plus earlier Follow-ups' facts of that run; query tools register new facts into it.
- Follow-up ID `fu-<UTC timestamp>` from the Clock; state and folders append-only; models and subagent settings come from the Program config (`model_roles`).
- CLI text compared in tests as plain text (no ANSI). Tests use the fake LLMPort only.

**Never:**
- Never call `start_weekly_run`, `run_compute` or the analysts; never create a new run record.
- Never write into `final/` or `review/` of the run, never change a stored row.
- No new fact namespaces, no number computed by an LLM, no answer key access, no outbound tool, no file/shell/web tool.
- No edits to `sprint-status.yaml`; shared files changed only additively (Story 4.2 runs in parallel).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Review run | run in review, fake orchestrator calls the SKU ranking tool, cites its facts | CLI prints each Claim with values filled in; `followups/<id>/followup-report.html` and `followup.json` written; state has the Follow-up and its new facts | — |
| Final run | run finalised | Same, folder `followups/<id>/` beside `final/`; every file of `final/` byte-identical (hashes) | — |
| Claim fails gate | answer has a literal number / unknown Citation | revision call(s); still failing → kept as unverified with reason in CLI and page; Error Log entries under the Follow-up ID | — |
| Model fails / cap | LLM error, cap reached, turn limit | Follow-up recorded with status text and no Claims; CLI says no answer, exit 1 | Error Log entry |
| Unknown run | run ID not in state | `Error: run … is not recorded …`, exit 1, nothing written | UnknownRunError |
| Blank question | `"  "` | refused, nothing written | InvalidRequestError |
| Source changed | reloaded week's dataset counts or gaps differ from the run record | refused, nothing written | SourceChangedError |

</intent-contract>

## Code Map

- `src/delivery_contracts/model_roles.py` -- `ModelRoleSettings`; add `SubagentSettings` and `subagents` mapping; defaults for the orchestrator.
- `config/programs/PRG-ERP.toml:114` -- orchestrator role; add tools, subagents, `max_turns = 20`.
- `src/delivery_contracts/analyst_output.py` -- `AnalystOutput`, `Statement`; `FollowupAnswer` extends it so the 3.9 gate works unchanged.
- `src/delivery_copilot/ports/llm.py` -- `LLMRequest`; add `subagents`, kept out of `input_key` when empty (recordings stay valid).
- `src/delivery_copilot/adapters/llm_claude_sdk.py:build_options` -- add `agents={name: AgentDefinition(...)}`, `tools=["Agent"]`, subagent tools on the MCP server.
- `src/delivery_copilot/hooks/guards.py`, `domain/guards.py` -- PreToolUse input carries `agent_type` inside a subagent; check per subagent; `Agent` call's `subagent_type` must be configured.
- `src/delivery_copilot/agents/query_tools.py` -- `bind_query_session`, `_answer` pattern for new read tools; `agents/toolbox.py` `PRODUCT_TOOLS` (additive).
- `src/delivery_copilot/application/agent_steps.py` -- `run_agent_steps`, `AgentStep`, `AgentInputs`, `AgentRunContext`: reused for the one orchestrator step (spend cap, recorder, session binding).
- `src/delivery_copilot/application/verification_gate.py:run_verification_gate` -- reused as is; revisions rebuild via `build_request`, so `AgentInputs.record.request` is None for Follow-ups (question is in the step's own prompt).
- `src/delivery_copilot/domain/report_section_finance_analyst.py` -- `ProsePart`, `CitationView`, `_parts` pattern for the page view.
- `src/delivery_copilot/domain/number_checks.py:split_fact_tokens`, `domain/facts.py:resolve_fact` -- the one resolver.
- `src/delivery_copilot/adapters/state_sqlite.py`, `state_migrations/` -- add `0004_followups.sql`; `stored_run` gives record, Signals and facts.
- `src/delivery_copilot/adapters/run_store_files.py` -- add Follow-up folder writer; `final/`/`review/` untouched.
- `src/delivery_copilot/bootstrap/weekly_run.py` -- `_program`, `build_source`, `build_guarded_llm` wiring to mirror.
- `scripts/demo_fake_run.py` -- pattern for the fake Follow-up demo script.

## Tasks & Acceptance

**Execution:**
- `src/delivery_contracts/model_roles.py`, `config/programs/PRG-ERP.toml` -- `SubagentSettings(model, effort, allowed_tools, max_turns)`, `ModelRoleSettings.subagents`; orchestrator: query tools, subagents `transcript-reader` (`find_utterances`) and `work-item-reader` (`find_work_items`, `work_items_blocked_by_dependency`) on Sonnet 5.5 -- config, not code.
- `src/delivery_contracts/followup.py` -- `FollowupAnswer(AnalystOutput)`: `claims` (≥1 Statement, each ≥1 Citation), no Signals.
- `src/delivery_copilot/ports/llm.py` -- `Subagent(name, description, prompt)`, `LLMRequest.subagents`.
- `src/delivery_copilot/adapters/llm_claude_sdk.py` -- AgentDefinitions from request + role config (`background=False`); unknown subagent → `LLMConfigError`.
- `src/delivery_copilot/domain/guards.py`, `hooks/guards.py` -- subagent-aware allow-list and `subagent_type` check; no path check on `Agent`.
- `src/delivery_copilot/domain/week_reads.py`, `agents/read_tools.py`, `agents/toolbox.py` -- `find_utterances`, `find_work_items`: capped, marked text, with left-out counts.
- `src/delivery_copilot/domain/followup.py` -- `FollowupRecord`, `make_followup_id`, `resolve_text`, new-fact selection, source-change check, orchestrator inputs JSON.
- `src/delivery_copilot/agents/followup.py`, `agents/prompts/followup_*.md` -- orchestrator request and subagent definitions.
- `src/delivery_copilot/domain/followup_report.py`, `ports/artifact.py`, `adapters/followup_report_html.py`, `adapters/templates/followup_report/page.html.j2` -- Follow-up Run Report view and offline page (synthetic label, link to the Weekly Run, Claims with fact links, unverified reasons, fact sources, data gaps, Error Log, cost).
- `src/delivery_copilot/ports/state.py`, `adapters/state_sqlite.py`, `state_migrations/0004_followups.sql` -- `FollowupStatePort`: `record_followup`, `followups`, `followup_facts`; append-only triggers.
- `src/delivery_copilot/ports/run_store.py`, `adapters/run_store_files.py` -- `write_followup` into `followups/<id>/` (exclusive create).
- `src/delivery_copilot/application/followup.py` -- `ask_followup` use case.
- `src/delivery_copilot/bootstrap/followup.py`, `cli/main.py` -- `ask_weekly` composition and `copilot ask`.
- `scripts/demo_fake_followup.py`, `README.md` -- fake path (no key) and docs.
- Tests mirror each file above; the I/O matrix rows are application tests.

**Acceptance Criteria:**
- Given a run in review, when `copilot ask --run <id> "<q>"` runs, then the orchestrator request names role `followup_orchestrator` (Opus 5.5 in config) with two subagents on Sonnet 5.5 and only allow-listed tools, the guard hook and spend cap apply, and no Weekly Run step runs.
- Given the draft answer, when it reaches the gate, then every Claim has a Citation, only fact tokens carry numbers, failing Claims are revised at most twice then unverified, and the CLI shows values from `resolve_fact`.
- Given a finished Follow-up, then state holds question, answer and new facts against the run, and `followup-report.html` exists in the Follow-up folder.
- Given a finalised run, when asked, then `final/` is unchanged and the Follow-up folder is linked in state.

## Spec Change Log

## Review Triage Log

### 2026-12-02 — Review pass
- verdicts: 32 findings — high 0, medium 9, low 13, false 3, maybe-false 7
- findings:
  - `[maybe-false]` `[defer]` (intent) AC1's live behaviour (Opus delegating to SDK subagents, hooks/cap/tracing inside them) is only tested at the options and hook-function surface — settled by one paid `copilot ask` run; tests may not call a real model.
  - `[medium]` `[patch]` (blind) Same-second Follow-up IDs on one run clash only at `write_followup`, after the model was paid — folder existence now checked before any model call.
  - `[low]` `[reject]` (blind) Files written before state; a StateError leaves an orphan folder — needs two Follow-ups of one run racing on the same new fact; same order as the Weekly Run; reordering only moves the failure.
  - `[medium]` `[patch]` (blind) Page links to `review/run-report.html`, deleted at finalisation — page now also links the `final/` page with a note.
  - `[maybe-false]` `[defer]` (blind) Source check compares counts and gaps only; changed values with equal counts pass — would need a snapshot content hash stored on the run record (medium if true).
  - `[medium]` `[patch]` (blind) Orchestrator is offered the readers' tools that the hook denies, wasting turns and writing Error Log entries — orchestrator prompt now says those tools are reached only through the readers.
  - `[low]` `[reject]` (blind) No limit on subagent starts — bounded by the orchestrator's turn limit (each Agent call is one turn) and the spend cap.
  - `[medium]` `[patch]` (blind) Only `subagent_type` and `model` of an Agent call are checked; `run_in_background` would pass — a truthy `run_in_background` is now denied and logged.
  - `[medium]` `[patch]` (blind) CLI omits suspected injections and their unverified reasons — `answer_text` now lists them.
  - `[low]` `[reject]` (blind) Read tools catch only QueryError — other exceptions are programming errors, same contract as the 6.1 query tools.
  - `[maybe-false]` `[defer]` (blind) Follow-up uses today's Program config, not the run's — would need the run's config snapshot; record keeps `config_sha256` (medium if a config changed between run and ask).
  - `[maybe-false]` `[defer]` (blind) Orchestrator prompt lists every fact of the run and grows with Follow-ups — settled by measuring prompt size on a real run (medium if it crowds the context).
  - `[false]` `[reject]` (blind) `followups()` unused — the spec's FollowupStatePort asks for it; tested; Story 6.3 reads it.
  - `[low]` `[reject]` (blind) Claim location keys built by hand in CLI and page — format fixed by `claims._walk`; now covered by tests on both surfaces.
  - `[false]` `[reject]` (blind) `_WorkItemArgs` not strict — strict mode would refuse the status enum given as a JSON string; deliberate.
  - `[low]` `[patch]` (blind) Missing tests: append-only triggers on the new tables — tests added (same-second and injection cases covered by the patches above).
  - `[medium]` `[patch]` (verification-gap) No Follow-up-level test calls a read tool, so a missing `bind_week_reader` would pass — test added through `ask_followup`.
  - `[medium]` `[patch]` (verification-gap) No test checks a revision request carries facts registered during the first call — assertion added.
  - `[medium]` `[patch]` (verification-gap) No test of an unverified suspected-injection reason on the page — test added.
  - `[low]` `[reject]` (verification-gap other) Files before state — same as the orphan-folder row.
  - `[medium]` `[patch]` (edge) Same-second ID clash — grouped with the blind row; patched.
  - `[low]` `[reject]` (edge) Orphan folder on StateError — grouped with the blind row.
  - `[low]` `[reject]` (edge) OSError from a `followups` file or a failed page write — needs a hand-made file at that path; unlikely; adds branches.
  - `[medium]` `[patch]` (edge) Broken link after finalisation — grouped; patched.
  - `[medium]` `[patch]` (edge) `run_in_background` on Agent calls — grouped; patched.
  - `[low]` `[reject]` (edge) `agent_type` without `agent_id` shares one counter — fails toward more restriction; the SDK sends both inside a subagent.
  - `[maybe-false]` `[defer]` (edge) Source check misses value changes; gap order — grouped with the blind row; gaps come in load order.
  - `[low]` `[reject]` (edge) No length cap on the question — unlikely; the spend cap and turn limit bound the cost; adds a guard.
  - `[medium]` `[patch]` (edge) CLI omits injections — grouped; patched.
  - `[low]` `[reject]` (edge) Read tools raise non-QueryError — grouped with the blind row.
  - `[maybe-false]` `[defer]` (edge) Each Follow-up gets a full run cap; cumulative spend across Follow-ups is unbounded — a Follow-up Run is its own run with its own cap (README now says so); a cumulative cap per Weekly Run is a product decision.
  - `[false]` `[reject]` (edge) Orchestrator "only allow-listed tools" claim — the hook denies the readers' tools to the orchestrator (tested); prompt now says so too.

## Design Notes

- Folder `runs/<p>/<run_id>/followups/<id>/` for both review and final runs: inside the run folder (FR-10), outside `review/` (deleted at finalisation, FR-26) and `final/` (immutable, AD-14). State records the relative folder and the run's status when asked.
- Error Log entries and the trace use the Follow-up ID as run ID, so its page lists its own entries; the record links the Weekly Run.
- Revisions re-run the orchestrator with its tools (same `build_request`).

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports` -- expected: clean
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- expected: all pass, coverage gates hold

**Manual checks:**
- `uv run python scripts/demo_fake_run.py --week 5`, then `uv run python scripts/demo_fake_followup.py --run <run_id> "Which SKUs block most UAT scenarios?"` prints resolved Claims and the page path.

## Auto Run Result

Status: done

**Summary.** `copilot ask --run <run_id> "<question>"` starts a Follow-up Run on a recorded week without re-running it. An orchestrator on `claude-opus-5-5` gets the three Story 6.1 query tools and two SDK `AgentDefinition` subagents on `claude-sonnet-5-5` (`transcript-reader` with `find_utterances`, `work-item-reader` with `find_work_items` and the Dependency query), all from the Program config. It runs through the same guarded port, hooks (per-subagent allow-lists, configured `subagent_type` only, no model override, no background), spend cap and tracer as Epic 3. Its `FollowupAnswer` goes through the unchanged Story 3.9 gate; the CLI prints it with values from the fact resolver; the Follow-up and its new facts are recorded append-only (migration 0004) and written to `runs/<program>/<run_id>/followups/<followup_id>/` (page and `followup.json`), never into `review/` or `final/`.

**Files changed.**
- `src/delivery_contracts/model_roles.py`, `config/programs/PRG-ERP.toml` — subagent settings per role; orchestrator tools, readers, 20 turns.
- `src/delivery_contracts/followup.py` — `FollowupAnswer` (cited Claims, no Signals).
- `src/delivery_copilot/ports/llm.py`, `adapters/llm_claude_sdk.py`, `agents/claim_revision.py` — subagents on the request, `AgentDefinition`s and the `Agent` tool.
- `src/delivery_copilot/domain/guards.py`, `hooks/guards.py` — subagent-aware guard checks.
- `src/delivery_copilot/domain/week_reads.py`, `agents/read_tools.py`, `agents/toolbox.py` — capped, marked read tools for the readers.
- `src/delivery_copilot/domain/followup.py`, `domain/followup_report.py`, `domain/errors.py` — record, ID, resolver text, source check, inputs, page view.
- `src/delivery_copilot/agents/followup.py`, `agents/prompts/followup_*.md` — orchestrator request and subagent prompts.
- `src/delivery_copilot/ports/{artifact,state,run_store}.py`, `adapters/{followup_report_html,state_sqlite,run_store_files}.py`, `state_migrations/0004_followups.sql`, `templates/followup_report/page.html.j2` — page, state, folder.
- `src/delivery_copilot/application/followup.py`, `bootstrap/followup.py`, `bootstrap/weekly_run.py`, `cli/main.py` — use case, composition, `copilot ask`.
- `scripts/demo_fake_followup.py`, `README.md` — fake path and docs; tests mirror every file.

**Review.** 32 findings: 9 patch rows (8 medium, 1 low) applied by the implementer; 5 deferred (frontmatter `deferred`); 18 rejected with reasons in the triage log.

**Follow-up review recommended: true.** Patched: medium 8, low 1, high 0. Named unverified risk: the live multi-agent path — the real CLI sending `agent_type`/`agent_id` to PreToolUse inside subagents, the `Agent` tool name, and the readers reaching the copilot MCP server — has run only with fakes; one paid `copilot ask` settles it.

**Verification.** `ruff format --check .`, `ruff check .`, `mypy` (396 files), `lint-imports` (11 kept): clean. `pytest` and `GITHUB_ACTIONS=true pytest`: 3675 passed, coverage 99.53%. Manual: demo week 5, fake Follow-up printed resolved Claims and the page path; after `copilot finalise`, a second Follow-up wrote `followups/<id>/` and the SHA-256 of every `final/` file was unchanged.

**Residual risks.** Live SDK behaviour above; migration number 0004 may clash with a parallel story on merge; TDD was partial for the Follow-up domain, report view, HTML renderer and use case (code before tests); deferred items in frontmatter.
