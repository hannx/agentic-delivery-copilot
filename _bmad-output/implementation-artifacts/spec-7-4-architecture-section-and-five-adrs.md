---
title: 'Story 7.4: Architecture section and five ADRs'
type: 'feature'
created: '2026-12-02'
status: 'done'
baseline_revision: '8be49d80f77059f8e0102ac0c268dbbe135493a2'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/_bmad-output/implementation-artifacts/epic-7-context.md'
  - '{project-root}/_bmad-output/planning-artifacts/architecture/architecture-agentic-delivery-copilot-2026-11-25/ARCHITECTURE-SPINE.md'
warnings: []
deferred: []
---

<intent-contract>

## Intent

**Problem:** A VP Deployment reviewing the repository (UJ-4) cannot check the technical decisions in minutes: there are no ADRs, and the README has no architecture diagram or links to where each Agent SDK mechanism lives (FR-65, FR-71).

**Approach:** Write five short ADRs under `docs/adr/`, each grounded in and citing the spine's AD-n decisions, and add one additive "Architecture" section to the README with a Mermaid diagram and a table linking each mechanism to its real files. Everything is checked against the code at baseline 8be49d8.

## Boundaries & Constraints

**Always:**
- Five ADRs, each under one page (~450 words max), each with Status, Date, Context, Decision, Alternatives, Consequences, and a "Grounded in" line citing AD-n and FR/G/NFR IDs.
- ADR topics: (1) Claude Agent SDK rather than LangGraph; (2) MCP as the source interface; (3) numbers computed by code, not the LLM (G-8); (4) judge from another model family; (5) DM review in the CLI, with Slack for Tech Lead Signals.
- Say plainly what is not built: the cross-family judge (Story 4.3, backlog; no Mistral dependency in `pyproject.toml`); Slack, MessagingPort and Tech Lead Signals (Epic 8, Phase 2); the SteerCo guideline Skill and the Pack writer (Stories 5.3, Epic 5 backlog); the model-based Citation support verifier (Story 3.10, backlog); demo replay (Story 7.1).
- README section names and links: SDK subagents (Follow-up Run, Story 6.2), Skills (RAID rubric; SteerCo guideline not built), hooks, the verification gate, the MCP server. Relative links only, each to a file that exists.
- Diagram in Mermaid, adapted from `docs/architecture/diagrams.md`, showing only what exists plus clearly labelled planned parts.
- PRD glossary terms (Weekly Run, Follow-up Run, Signal, Claim, Citation, Fact Registry, Run Report, SteerCo Pack, Override, Tech Lead Digest, Error Log, DM).
- Plain, short English; no filler.

**Never:**
- No edits to existing README text outside the new section (one link line in the existing Layout list is not allowed either; the section itself links the ADRs).
- No code, test or config changes. Do not edit `sprint-status.yaml`.
- No local folder paths, real names or real figures. No invented measured results (no eval report exists).
- Do not describe planned parts as working.

</intent-contract>

## Code Map

- Spine `ARCHITECTURE-SPINE.md` -- AD-1 hybrid run (Weekly Run pipeline, Follow-up orchestrator), AD-2 deps + import-linter, AD-3 source via SourcePort, AD-5 Fact Registry and `[[fact:<id>]]`, AD-7 checks where they fire, AD-8 structured output, AD-9 models per role (judge Mistral), AD-12 prompts/Skills as files, AD-13 channels (CLI now, Slack Phase 2), AD-15 agent runtime boundary. Memlog: alternatives considered (pure pipeline, pure orchestrator; LLM writes numbers and code verifies after).
- `pyproject.toml` -- `claude-agent-sdk==0.2.189`, `mcp==2.3.0`; no LangGraph, no `mistralai`; `[tool.importlinter]` contracts.
- `src/delivery_copilot/adapters/llm_claude_sdk.py` -- `build_options`: `setting_sources=[]`, in-process server via `create_sdk_mcp_server`, `AgentDefinition` per subagent (`background=False`), `output_format` JSON schema, local plugin + `skills`, `hooks`, `max_turns`, `max_budget_usd`.
- `src/delivery_copilot/hooks/guards.py` -- PreToolUse hook: allow-list (per subagent), turn backstop, write guard; fail closed; Error Log + trace. Checks in `src/delivery_copilot/domain/guards.py`. Spend cap checked before each call in `src/delivery_copilot/application/agent_steps.py`.
- `src/delivery_copilot/agents/followup.py`, `src/delivery_copilot/application/followup.py`, prompts `src/delivery_copilot/agents/prompts/followup_*.md`, config `config/programs/PRG-ERP.toml` `[model_roles.roles.followup_orchestrator]` + `subagents.transcript-reader` / `work-item-reader` -- SDK subagents.
- `src/delivery_copilot/agents/query_tools.py`, `read_tools.py`, `toolbox.py` -- in-process tools; query tools register results as facts.
- `src/delivery_copilot/agents/runtime/skills/raid-rubric/SKILL.md`, `runtime/.claude-plugin/plugin.json`, `runtime_dir.py`; role `risk_analyst` `skills = ["raid-rubric"]`.
- `src/delivery_copilot/application/verification_gate.py` (MAX_REVISIONS, unverified), `src/delivery_copilot/domain/claim_checks.py`, `number_checks.py`, `people_checks.py`.
- `src/delivery_copilot/domain/facts.py` (`resolve_fact`), `src/delivery_contracts/facts.py`, `src/delivery_copilot/application/compute.py`, `domain/compute_*.py`.
- `src/mcp_delivery_data/server.py` (7 read-only tools, answer key refused), `src/delivery_contracts/source.py`, `src/delivery_copilot/ports/source.py`, `src/delivery_copilot/adapters/source_mcp.py` (validation, quarantine, gaps, marking).
- `src/delivery_copilot/application/weekly_run.py`, `agent_steps.py` -- parallel analysts, merge, gate.
- `src/delivery_copilot/cli/main.py`, `cli/override.py`, `cli/report_miss.py` -- CLI commands `run`, `finalise`, `override`, `ask`, `report-miss`, `eval`. No messaging port in `src/delivery_copilot/ports/`.
- `src/delivery_copilot/ports/llm.py`, `adapters/llm_fake.py`, `adapters/llm_recording.py` -- LLMPort, fake and record/replay.
- PRD FR-51 (Panickssery et al., NeurIPS 2024; kappa ≥ 0.6), FR-65, FR-71, F4, F5, NFR-8; epics Story 4.3.

## Tasks & Acceptance

**Execution:**
- `docs/adr/README.md` -- index of the five ADRs with status -- entry point for the reader.
- `docs/adr/0001-claude-agent-sdk-not-langgraph.md` -- ADR 1 (AD-1, AD-8, AD-9, AD-15).
- `docs/adr/0002-mcp-as-the-source-interface.md` -- ADR 2 (AD-2, AD-3, AD-15, NFR-1, NFR-2).
- `docs/adr/0003-numbers-computed-by-code.md` -- ADR 3 (AD-5, AD-7, G-8).
- `docs/adr/0004-judge-from-another-model-family.md` -- ADR 4 (AD-9, FR-51); status Accepted, not yet built.
- `docs/adr/0005-dm-review-in-the-cli-slack-for-tech-leads.md` -- ADR 5 (AD-13, NFR-8, F4, F5); Slack part Phase 2.
- `README.md` -- add one "Architecture" section before "Layout": Mermaid diagram, mechanism table with links, built/not-built line, link to ADRs and `docs/architecture/diagrams.md`.
- `docs/build-log.md` -- append one Story 7.4 row in the existing format.

**Acceptance Criteria:**
- Given `docs/adr/`, when opened, then it holds five ADRs, each under one page, with status, date, Context, Decision, Alternatives, Consequences and cited AD-n.
- Given the README Architecture section, when read, then it shows a Mermaid diagram and names and links SDK subagents, Skills (RAID rubric; SteerCo guideline marked not built), hooks, the verification gate and the MCP server to existing files.
- Given every relative link in the new files and section, when resolved from the file's folder, then the target exists.
- Given every claim about code, when checked at the baseline, then it matches the code; planned parts are labelled with their story or phase.

## Spec Change Log

## Review Triage Log

### 2026-12-02 — Review pass
- verdicts: 23 findings — high 0, medium 7, low 10, false 6, maybe-false 0
- findings:
  - `[medium]` `[patch]` (edge) ADR 0003 says rounding happens only in `resolve_fact`; costs and hours are rounded elsewhere — now "a fact's value is rounded only there".
  - `[low]` `[patch]` (edge) ADR 0003 digits exemption omits that the Finance Analyst gets no quote or anchor exemption — clause added, links `FINANCE_CLAIM_RULES`.
  - `[medium]` `[patch]` (edge) Diagram revise loop drawn to the Risk Analyst only — now to all three analysts and the Follow-up orchestrator.
  - `[medium]` `[patch]` (edge) Diagram hooks edge misses Finance and Scope Analysts (hooks set per role on every call) — edge now covers A1, A2, A3, FU, SUB.
  - `[low]` `[patch]` (edge) Planned Slack and judge nodes had no edges — dashed edges added (final → Slack, judge → Evals).
  - `[medium]` `[patch]` (blind) Revise loop to A1 only — same group as above.
  - `[medium]` `[patch]` (blind) Hooks reach too few agents — same group as above.
  - `[low]` `[patch]` (blind) State node fed only by Merge — added CLI → State (Overrides, reported misses) and gate → State (Error Log).
  - `[medium]` `[patch]` (blind) Built tracing and code-scored evals missing from the diagram — Langfuse and Evals nodes added.
  - `[low]` `[patch]` (blind) ADR dates are writing dates, not decision dates — "Decided 2026-11-25 (architecture spine); recorded 2026-12-02".
  - `[low]` `[reject]` (blind) Only ADR 0004 has revisit triggers — not required by the ADR format in the story; ADRs are at the one-page limit.
  - `[low]` `[patch]` (blind) ADR 0003 omits AD-5's escaping half — added: text is autoescaped, never a template; links both renderers.
  - `[low]` `[patch]` (blind) ADR 0005 Alert cap stated loosely — now per Workstream per Weekly Run, per-Program config, FR-29 `[ASSUMPTION]`.
  - `[medium]` `[patch]` (blind) ADR 0005 describes the MessagingPort in the present tense — marked "(Phase 2, not built)" inline.
  - `[medium]` `[patch]` (blind) ADR 0001 says adapter tests catch SDK breaking changes; they only check built options offline — softened.
  - `[low]` `[reject]` (blind) No test keeps doc links valid — intent limits the story to docs/ and README.md; noted as a follow-up for the owner.
  - `[low]` `[patch]` (blind) Panickssery et al. unlinked; LangGraph alternative not pointed at the research note — arXiv link and research link added.
  - `[false]` `[reject]` (intent) SteerCo guideline Skill cannot be linked — it does not exist (Story 5.3 backlog); the brief requires saying so, which the README does.
  - `[false]` `[reject]` (intent) No executable accuracy check — same root as the link-test finding; docs-only scope; checked by script and four reviewers this pass.
  - `[false]` `[reject]` (intent) ADRs 0004 and 0005 describe unbuilt decisions — both are labelled "not yet built" in status and consequences, as required.
  - `[low]` `[patch]` (intent) PRD calls Claim checks "hooks" (F7, FR-66) while the docs say only tool-call guards are hooks — note added in the Hooks row.
  - `[false]` `[reject]` (intent) Two diagram sources may drift — the README links `diagrams.md` deliberately; the README diagram is the summary view.
  - `[false]` `[reject]` (intent) Extras (runtime row, built/not-built line, build-log row) — additive, within docs/, no harm named.
  - (verification-gap layer: no findings; docs only.)
  - `[false]` `[reject]` (intent) `report-miss` may not be registered in the CLI — it is: `add_report_miss(app, ...)` in `cli/main.py`.

## Design Notes

ADR numbering `0001`–`0005` (Nygard style) so later ADRs append. Each ADR's Alternatives section names at least two options and why each lost. ADR 1's honest trade-off: SDK is pre-1.0 (exact pin), Claude-only runtime; vendor lock-in is contained by LLMPort.

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports && uv run pytest` -- expected: all pass.
- Scratchpad link checker over `docs/adr/*.md` and `README.md` -- expected: no missing targets.

**Manual checks:**
- `wc -w docs/adr/0*.md` -- each ADR ≤ ~450 words.
- `grep -rn "/Users/" docs/adr README.md` -- no output.

## Auto Run Result

- **Summary:** Five ADRs and an index in `docs/adr/`, each under one page and grounded in the spine's AD-n decisions, and an additive Architecture section in the README with a Mermaid diagram and a table linking each Agent SDK mechanism to its files. Unbuilt parts (judge, Slack and MessagingPort, Pack writer and SteerCo guideline, support verifier, demo replay) are labelled with their story or phase.
- **Files:** `docs/adr/README.md` (index); `docs/adr/0001`–`0005` (the five ADRs); `README.md` (new Architecture section, additions only); `docs/build-log.md` (Story 7.4 row).
- **Review:** 4 layers, 23 findings. Patched: 7 medium, 10 low (as grouped: diagram loop/hooks/state/evals/tracing, rounding, Finance exemption, escaping, Alert cap, MessagingPort tense, SDK-upgrade claim, dates, links, hooks wording, runtime built-ins). Deferred: none. Rejected: revisit triggers (not required, at page limit), link-check test (outside docs-only scope; follow-up), and 6 false findings listed in the triage log.
- **Follow-up review recommended:** true — 2+ medium patched. Named unverified risk: the README Mermaid diagram has not been rendered (no Mermaid renderer available offline); check it on GitHub after push.
- **Verification:** `ruff format --check .`, `ruff check .`, `mypy` (423 files), `lint-imports` (11 kept), `pytest` (3854 passed, 99.44%) all pass. Scratchpad link checker: 0 missing targets across README, ADRs and build log. No local paths. README diff has 0 removed lines.
- **Residual risks:** Mermaid render unverified; doc links to code have no automated guard and can break on a rename.
