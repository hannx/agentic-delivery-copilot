# Review: Rubric walker (good-spine checklist)

**Target:** `ARCHITECTURE-SPINE.md` (draft, 2026-11-25) with `.memlog.md`; checked against the PRD (`prd.md`, `addendum.md`), `docs/engineering-guidelines.md` and the existing repo scaffold.
**Context:** greenfield (empty package folders exist), initiative altitude (fixes invariants for features/epics), solo author who does not code, Claude Code builds it.
**Lint:** `lint_spine.py`: 0 findings (run with `python3`; `uv` is not installed on this machine).

## Verdict

A strong, well-chosen spine (hexagonal + code pipeline, Fact Registry, code-computed Signal key, one-implementation checks), but **not yet safe to hand to Claude Code**. The agent runtime boundary is left open: how agents reach source data, and what the SDK subprocess can see in the repo. Several AD Rules contradict PRD consequences or can't do what they claim (AD-3 vs FR-26, AD-5 numerals, AD-6 vs FR-69, hook placement in AD-7/AD-11). Run lineage and eval isolation of state are also undecided. The fixes are small amendments, not a redesign.

## Checklist summary

| Check | Result |
|---|---|
| Fixes the real divergence points for features/epics | Mostly. Misses: agent runtime boundary, source data contract, run lineage, fact reference format and sensitivity, the Draft step, Slack process model |
| Every AD Rule enforceable and prevents its divergence | No. AD-3, AD-5, AD-6, AD-7 and AD-11 each have a rule that conflicts with the PRD or sits at a layer that can't enforce it |
| Nothing in Deferred lets units diverge | Mostly OK. "Hosting: none" silently covers the Phase 2 Slack listener; "full DB schema" is fine once AD-6 keys and run lineage are fixed |
| Named tech verified-current | Agent SDK 0.2.x (PyPI shows 0.2.1xx) and MCP SDK 2.x (2.0 is stable, 2.3 is current) check out. The memlog has no `version` entries recording the checks. The model IDs (Sonnet/Opus/Haiku 5.5) were not verified |
| Ratifies, doesn't contradict existing reality | Minor conflict: the scaffold has `data/synthetic/`, `evals/golden/` and `evals/rubrics/`, but the tree places the synthetic data inside `src/mcp_delivery_data/`. The guidelines' `config/` package is dropped without saying so |
| Covers the spec's capabilities | Most are covered. Gaps: FR-23 conversational edit and FR-33 rule structuring (no paradigm, no model role), FR-41 Critic placement, the G-1 check layer, FR-37 register source of truth, FR-67 replay of state |
| Every dimension decided / deferred / open | Gaps: the agent runtime sandbox, the MCP transport and launch, the Phase 2 Slack process model, the demo/offline composition, and API retry/rate-limit policy |
| Diagrams valid mermaid, consistent with ADs | All three parse. The dependency graph is missing edges AD-7 implies (hooks → ports) and cli → application, and does not place `evals` or `mcp_delivery_data`. The Weekly Run flow has no Draft step, and the revise loop points only at the Risk Analyst |
| Seed minimal | Yes. Stack has a few "current" (unpinned) entries, acceptable given uv.lock |

---

## Critical

### C-1. The agent runtime boundary is not fixed: two paths to source data, and an unsandboxed SDK subprocess
**Location:** AD-2, AD-3, AD-7, AD-8; memlog decision "Deterministic tools are exposed in-process via the SDK (@tool + create_sdk_mcp_server); source data via the separate read-only MCP server", which never made it into the spine.
**Problem:**
1. Nothing says whether an agent may attach the `mcp_delivery_data` server directly (as SDK `mcp_servers`) or only reaches data through in-process tools that call SourcePort.
   - The Follow-up Run orchestrator "chooses … deterministic tools itself". The natural SDK move is to attach the MCP server to the agent.
   - That path bypasses AD-8 boundary validation and quarantine, AD-5 fact registration, and FR-46 source-text marking.
   - One story will build it one way and the next story the other way.
2. The Claude Agent SDK runs a Claude Code subprocess, and nothing constrains what that subprocess can see.
   - It comes with built-in tools (Read, Write, Bash, Glob, WebFetch).
   - Depending on `setting_sources`, it loads the cwd's `CLAUDE.md` and `.claude/skills/`. In this repo those are the BMAD dev skills and the build instructions.
   - The answer key (FR-7) and the held-out seed sit on the same filesystem.
   - A hook guard (AD-7) is a second line of defence. The first line, never granting the capability, is not decided.
   - This puts FR-7, FR-47 and the integrity of the whole eval (SM-1) at risk.
3. Where Skills physically live is also unsettled.
   - AD-12 says Skills live under `agents/`.
   - The SDK discovers Skills from `.claude/skills/` in enabled setting sources, or from a plugin directory.
   - FR-71 needs real SDK Skills, not prompt files named "skill".

**Suggested fix:** add one AD, "Agent runtime boundary", whose Rule says:
- Agents never attach the source MCP server. They get only in-process SDK tools defined in `agents/`, and those tools call SourcePort, StatePort and the domain. `mcp_delivery_data` is reached only by the SourcePort MCP-client adapter.
- Every agent runs with an explicit `allowed_tools` list, with built-in file, shell and web tools disallowed, and with `setting_sources` set explicitly so the repo's `CLAUDE.md` and `.claude/` are never loaded. Its cwd is the current run folder.
- Copilot Skills are packaged where the SDK loads them, for example a local plugin directory under `src/delivery_copilot/agents/`, loaded via the SDK `plugins` option. Verify this against the current SDK docs.
- A CI test asserts that the built options for every agent role match this rule.

---

## High

### H-1. AD-3 "never modified" contradicts FR-26 (intermediate versions deleted at final) and FR-24 (DM edits the .pptx in place)
**Location:** AD-3 Rule, Run outputs bullet.
**Problem:**
- FR-26 requires deleting intermediate pack versions once the DM confirms the final version. AD-3 says run outputs are written once and never modified.
- FR-24 (Phase 2) has the DM editing the .pptx directly. If she edits a file inside the immutable folder, the invariant breaks.
- A builder must violate either the AD or the FR.

**Fix:** amend the rule to "write-once per file, never edited in place".
- Intermediate pack versions are the single exception: they are deleted only by the finalisation use case, after the final version and the send copy are written.
- The DM edits a working copy, which the copilot ingests as a new version file.

### H-2. AD-5 "agents never write numerals" is overbroad and unenforceable, and the fact-reference contract is unspecified
**Location:** AD-5 Rule.
**Problem:**
- FR-12 has the Risk Analyst propose likelihood and impact (1–5). Those are numbers from the LLM, legitimately, as structured judgment fields.
- FR-39 requires word-for-word quotes, and quotes contain numerals ("5 years of history, not 2").
- Citations contain digits (`INT-402`).
- Builders will each draw the line differently (strip quotes, reject Work Item IDs, block risk scoring).
- The reference syntax agents use for facts in prose (for example `{{fact:burn.ws_data_migration}}`) is a cross-unit contract: agents, renderers, the number check and the eval all read it. It is not fixed.
- Facts carry no sensitivity tag. Yet the G-7 client-safe check (FR-42 "any value derived from internal-financial fields") and the G-2 Tech Lead check need to know which facts are internal.

**Fix:** reword the Rule:
- Agent prose may contain no computed quantities.
- Numbers appear only as fact references, as bounded judgment fields in the structured model (likelihood and impact, typed `int` 1–5), or inside verbatim quotes and IDs, which are checked as Citations.
- Fix the fact-reference token format.
- Add `sensitivity: internal_financial | client_safe` (and `money: bool` for G-2) to the Fact model, so client-safe and Tech Lead checks are lookups, not heuristics.

### H-3. The AD-6 Signal key contradicts the FR-69 matcher and is unstable week to week
**Location:** AD-6 Rule.
**Problem:**
- The key is equality on `(category, sorted anchor set)`. FR-69 defines a match as "at least one [reference] in common" plus a compatible category, so it is an overlap test.
- "One domain function … used for … the eval matcher" therefore contradicts the PRD.
- Because the anchor set comes from whatever references the agent supplied, one extra or missing Work Item next week flips a Signal from ongoing to closed plus new. That breaks FR-73 history, Override carry-over (G-4) and detection lead time (FR-50).
- Transcript utterances are not anchor types. A Scope Creep CR Candidate anchored only on a quote would get an empty or Workstream-only key, so different CR Candidates collide.

**Fix:**
- Separate identity from matching. Use one domain module with two functions:
  - `signal_key` for exact identity within a run (the merge step);
  - `signal_link(prev, cur)` for week-to-week continuity and the eval, using FR-69's overlap rule.
- Include Transcript utterance IDs (or a normalized CR subject) as anchor types.
- Define the tie-break when one Signal overlaps several previous ones.

### H-4. AD-1 pipeline omits the Draft step (SteerCo Pack writer, cover message) and does not place the Critic or the Citation verifier
**Location:** AD-1 Rule; Weekly Run flowchart.
**Problem:**
- The pipeline goes "merge Signals → verification gate → render".
- AD-9 assigns a "SteerCo Pack writer" model, and the AD-7 gate checks pack style, placeholders and client-safe content. Those checks only make sense after an LLM drafting step that the pipeline doesn't have.
- The diagram also routes every gate failure back to the Risk Analyst only (`G -->|fail, max 2| A1`), while FR-40 sends a failing Claim back to the agent that wrote it.
- The Critic (FR-41, Phase 2) and the Haiku support verifier have no position in the pipeline.

**Fix:**
- Rule: load → compute Fact Registry → analysts ∥ → merge → **draft (Pack writer, cover message)** → gate (incl. support verifier; Critic slot in Phase 2) → render.
- The revise loop returns each failing Claim to its authoring role.
- Update the flowchart to match.

### H-5. Run lineage and eval isolation of state are undecided
**Location:** AD-3, AD-4; flowchart edge `M --> ST`.
**Problem:**
- FR-73 history, new/ongoing/closed status, Override carry-over and FR-50 lead time all depend on knowing which run is "last week's".
- Many things produce runs:
  - several runs for the same week (re-runs);
  - Follow-up Runs;
  - budget-stopped partial runs (FR-44);
  - demo replays;
  - 10 weeks × 3 repeats in the full eval (FR-52).
- The flowchart writes Signals to state before the gate. So an unverified or aborted run lands in history.
- AD-4's "one SQLite per Program" means eval repetitions would write into, and read history from, the DM's Program state.
- Two stories (F2 history, F8 eval runner) will each pick their own answer.

**Fix:** add a rule:
- Each run has a status (`completed` / `partial` / `failed`) and a parent run.
- History reads only the latest *completed* Weekly Run for the previous week.
- State is written once, at run completion.
- A StatePort instance is bound to a state store chosen by bootstrap. The eval runner always uses a fresh store per repetition and never the Program's store.

### H-6. Hook placement in AD-7 and AD-11 can't enforce what it claims (redaction, source-text marking, Slack recipient check)
**Location:** AD-7 Rule (hook list); AD-11 "Hooks redact personal data and secrets before anything reaches Langfuse or logs".
**Problem:** SDK hooks see only agent tool calls and agent lifecycle events.
- **Traces and logs:** these are emitted by application and adapter code through TracePort and `logging`, which SDK hooks never see. Redaction in hooks leaves those paths unredacted, and this repo is public, with public trace links (FR-66).
- **Source text:** in the Weekly Run the snapshot is loaded by code (AD-1 "load snapshot") and handed to analysts in the prompt. A PostToolUse marking hook never fires on that text, so FR-46 is unmet for the main path.
- **Slack:** messages are sent by application code through MessagingPort, not by an agent tool. An SDK hook cannot gate them.

**Fix:** state each check's single choke point:
- Redaction goes in the TracePort adapter plus a `logging` filter installed by bootstrap.
- Untrusted-text marking happens once, where source text enters prompts. This is a domain function called by the prompt assembler and by the in-process tool wrappers.
- The Slack recipient and content check runs inside the MessagingPort send path, in the application service before the adapter.
- Hooks keep only what is truly per-tool-call: the allow-list, the write and answer-key guard, and the turn/token budget.

### H-7. The source data contract between the generator/MCP server and the SourcePort adapter has no owner
**Location:** AD-3, AD-8; Layer table (`mcp_delivery_data` is a separate package); dependency graph (not shown).
**Problem:**
- NFR-1 calls for "a common data model". F1 stories (generator, MCP tools) and F2 stories (SourcePort adapter, domain models) are built separately, and the MCP tool names, record shapes and snapshot/week semantics are the contract between them.
- The spine doesn't say:
  - whether `mcp_delivery_data` imports `delivery_copilot.domain` models, duplicates them, or publishes its own schema;
  - which side owns the schema;
  - the MCP transport (stdio subprocess launched by the adapter?).
- The answer key format shared between the generator and `evals` is also unowned. AD-6 and FR-69 matching depend on it, since the answer key must carry the same anchor IDs.

**Fix:**
- Add a rule:
  - The source contract (MCP tool names and the JSON schemas of the records) is owned by `mcp_delivery_data` as versioned schema files.
  - The SourcePort adapter validates those records into domain models.
  - `delivery_copilot` never imports `mcp_delivery_data`, and vice versa. Add this to the import-linter contract.
  - Transport is stdio, and the adapter launches the server.
  - The answer key schema references the same source IDs.
- Add both packages to the dependency graph.

### H-8. Phase 2 Slack needs a long-running listener; the operational envelope says "local only, CLI" and Deferred says "Hosting: none"
**Location:** Structural Seed diagram, AD-13, Deferred "Hosting and deployment".
**Problem:**
- FR-30, FR-31 and FR-33 need button and thread callbacks (False Positive, Confirm/Reject, Tech Lead rules) to reach the copilot.
- That requires a running process (Socket Mode, or a public URL) that writes to the same SQLite store as the CLI. The listener also has to be running when the scripted Tech Lead reply arrives (FR-32).
- Nothing decides or defers how that process runs. AD-4 claims it prevents "concurrent-write corruption once the Slack bot arrives", but append-only inserts don't prevent SQLite lock contention.

**Fix:**
- Decide it now (cheap): Socket Mode, started by a CLI command such as `copilot slack listen` on the author's machine, with no public endpoint. Alternatively, list it explicitly as a Phase 2 open question with a revisit trigger.
- Add "SQLite in WAL mode with a busy timeout; one connection per process" to AD-4, or drop the concurrency claim from Prevents.

---

## Medium

### M-1. The dependency graph is inconsistent with the AD text
**Location:** first mermaid diagram vs AD-2 and AD-7.
- AD-7 says failed checks are written to the Error Log through StatePort, and hooks trace decisions (Conventions), yet `hooks` has edges only to `domain`. Add `HK --> PORTS`.
- `cli` has an edge only to `bootstrap`. Interactive DM review almost certainly imports application use cases and types. Add `CLI --> APP`, or state that cli gets everything through bootstrap.
- `evals` imports `application` but runs real models, so it needs wiring (`EVAL --> BOOT`). It also sits outside `src/`, so say whether the import-linter contract covers it.
- `mcp_delivery_data` is absent (see H-7).
- AD-2's text names `domain`, `application` and `agents` but not `hooks` or `evals`. The prose and the graph should state the same complete rule, because the graph *is* the import-linter contract.

### M-2. AD-1 doesn't classify the other LLM flows: conversational pack edits (FR-23) and Standing Rule structuring (FR-33)
**Location:** AD-1, AD-9.
- "No other flow uses a free-running orchestrator", but the DM review editor and rule structuring are LLM-driven flows with no stated paradigm and no model role.
- **Fix:** name them as single bounded agent calls (structured output → code applies the change → gate) and add their roles to AD-9's config.

### M-3. Follow-up Run facts vs immutable registry, and where Follow-up outputs live
**Location:** AD-3, AD-5.
- "Deterministic query tools (Follow-up Run) register their results as new facts", but the per-run Fact Registry is write-once.
- FR-10 says the answer is "attached to the Weekly Run". Nothing says whether the Follow-up gets its own folder with a parent link or is nested.
- **Fix:** a Follow-up Run has its own run folder and its own Fact Registry that extends its parent's (IDs namespaced). Its Run Report links to the parent.

### M-4. The FR-67 demo replay needs state, not just run folders
**Location:** AD-3 "Demo replay reads these folders", Deferred hosting.
- The replay shows an Override and finalisation (state in SQLite) offline from a clean clone, with no keys.
- It's not decided whether a recorded state store is committed alongside `runs/`, or whether state is rebuilt from run-folder logs.
- How bootstrap composes "replay mode" is also undecided: no LLM adapter, a no-op TracePort, a simulated Clock.
- **Fix:** add the replay composition to the seed and decide the source of state for replay.

### M-5. G-1 (no Signal about a person) has no enforcement layer
**Location:** AD-7 gate list.
- FR-11 requires that no Signal names or evaluates an individual. The gate list covers G-5, G-7 and G-8 checks but not G-1. G-1 is a legal guardrail (EU AI Act), so it deserves an explicit check.
- **Fix:** add a G-1 check to the gate. Signal models carry no person fields, and a deterministic check scans for staff names from the source person list.

### M-6. FR-37 rule register vs StatePort: two sources of truth
**Location:** AD-4, capability map F6.
- `rules.md` (FR-37) and the append-only rule history in SQLite could each be treated as the source.
- **Fix:** state that `rules.md` is a rendering generated from StatePort and never edited by hand or by agents (FR-47).

### M-7. Held-out seed leakage to the *builder*, and "frozen" is unenforceable
**Location:** AD-12.
- Claude Code writes the prompts and can read anything committed. If the held-out seed's data and answer key are generated and committed early, the builder can see them while writing prompts.
- **Fix:**
  - The held-out seed is not generated or committed until a `prompts-frozen` git tag exists.
  - CI fails if held-out artefacts appear before that tag.
  - CLAUDE.md tells the builder never to open `evals/` answer keys while working on prompts.

### M-8. The answer-key location is inconsistent between the AD and the tree, and the scaffold disagrees
**Location:** AD-3; text tree; repo scaffold.
- The generator lives in `mcp_delivery_data` but must write the answer key outside the tree that `mcp_delivery_data` serves. The tree puts the answer key in `evals/` and committed synthetic data in `src/mcp_delivery_data/`.
- The scaffold already has `data/synthetic/`.
- **Fix:** ratify concrete paths (e.g. `data/synthetic/<seed>/` served, `evals/answer_keys/<seed>/` not served) and state that the MCP server's root is the data directory only.

### M-9. Named tech verification isn't logged; model IDs unverified
**Location:** Stack, AD-9, memlog.
- The skill requires web verification logged as `version` entries, and the memlog has none.
- A spot-check found:
  - `claude-agent-sdk` 0.2.x is current (0.2.1xx on PyPI);
  - `mcp` 2.x is the stable line (2.3.x latest).
- "Claude Haiku 5.5" and the exact model IDs were not checked.
- **Fix:** log `version` entries with sources, and verify the model IDs before binding them.

### M-10. Revise-loop granularity and agent re-invocation unspecified
**Location:** AD-7.
- It's unclear whether "max 2" counts per Claim, per agent, or per run, and whether the revise loop re-runs the whole analyst or sends a targeted fix request. This affects cost (FR-44) and the trace shape (FR-40).
- **Fix:** one line: per Claim, a targeted re-ask to the authoring role with the failing CheckResult, counted per Claim.

## Low

- **L-1.** AD-10 says runs are "reproducible from (seed, clock)". That's only true for deterministic parts, because LLM output varies (FR-52 exists for that reason). Reword it to "deterministic steps and fixtures are reproducible".
- **L-2.** AD-4's append-only rule needs an enforcement mechanism: StatePort exposes no update/delete methods, plus a test that migrations and repository SQL contain no `UPDATE`/`DELETE` on log tables.
- **L-3.** The guidelines' `config/` package is dropped (config now lives in bootstrap per Conventions). Say so in the spine, since the guidelines defer to it.
- **L-4.** PRD Open Question 3 (smoke eval model in CI, Phase 2) and OQ5 (Langfuse public trace links) are neither decided nor carried as open questions in the spine.
- **L-5.** No retry, timeout or rate-limit convention for the Anthropic, Mistral and Langfuse adapters. The free-tier judge's rate limits are a known risk (PRD OQ4). Add a Conventions row.
- **L-6.** Week identity isn't defined: is "week" the Program's simulated week number from the snapshot, or a calendar week? This matters for run IDs and FR-69 "week no later than".
- **L-7.** Quarantined records (AD-8) have no named destination (run folder file? Error Log?).
- **L-8.** The Stack has "current" entries (Typer, Langfuse, Slack Bolt, tooling). Acceptable with uv.lock, but pin the major versions for Langfuse, whose SDK v2→v3 had breaking changes.
- **L-9.** The Structural Seed diagram puts the Eval runner outside the laptop boundary, and CI isn't linked to Anthropic for the Phase 2 smoke eval. These are cosmetic but misleading on the operational envelope.

## Counts

| Tier | Count |
|---|---|
| Critical | 1 |
| High | 8 |
| Medium | 10 |
| Low | 9 |
