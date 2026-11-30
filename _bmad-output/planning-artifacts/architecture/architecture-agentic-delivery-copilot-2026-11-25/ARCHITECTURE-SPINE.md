---
name: 'Agentic Delivery Copilot'
type: architecture-spine
purpose: build-substrate
altitude: initiative
paradigm: 'hexagonal (ports and adapters) with a code-controlled pipeline for the Weekly Run and an orchestrator agent for the Follow-up Run'
scope: 'Agentic Delivery Copilot MVP (F1–F10), Phase 1 focus; Phase 2 seams named'
status: final
created: '2026-11-25'
updated: '2026-11-26'
binds: [F1, F2, F3, F4, F5, F6, F7, F8, F9, F10, G-1, G-2, G-3, G-4, G-5, G-6, G-7, G-8, NFR-1, NFR-2, NFR-3, NFR-4, NFR-5, NFR-6, NFR-7, NFR-8]
sources:
  - _bmad-output/planning-artifacts/prds/prd-agentic-delivery-copilot-2026-11-24/prd.md
  - _bmad-output/planning-artifacts/prds/prd-agentic-delivery-copilot-2026-11-24/addendum.md
  - docs/engineering-guidelines.md
companions: []
---

# Architecture Spine — Agentic Delivery Copilot

## Design Paradigm

**Hexagonal (ports and adapters).** The domain core (models, calculations, rules, checks) is pure Python with no I/O. The application layer runs use cases (Weekly Run, Follow-up Run, DM review, eval runs) and reaches the outside only through ports. Adapters implement ports. One composition root wires them.

| Layer | Package | Holds |
| --- | --- | --- |
| Contracts | `delivery_contracts` | Shared Pydantic schemas: source data model, ID formats, answer-key schema, fact-ID namespace, Signal and Error Log shapes |
| Domain | `delivery_copilot.domain` | Fact Registry, calculations (margin, EVM, Earned Schedule, risk banding), Signal identity and linking, effective state, checks |
| Ports | `delivery_copilot.ports` | `Protocol` interfaces: SourcePort, StatePort, RunStorePort, ArtifactPort, MessagingPort, LLMPort, TracePort, Clock |
| Application | `delivery_copilot.application` | Weekly Run pipeline, Follow-up Run, DM review, verification gate, revise loop, command handlers |
| Agents | `delivery_copilot.agents` | Agent definitions, prompts and Skills as files, output schemas, in-process deterministic tools |
| Hooks | `delivery_copilot.hooks` | Agent SDK hook callbacks that call domain checks |
| Adapters | `delivery_copilot.adapters` | MCP source client, SQLite state, run store, HTML and pptx renderers, Slack, Langfuse, Claude and judge clients |
| Entry | `delivery_copilot.cli`, `delivery_copilot.bootstrap` | Typer CLI; composition root |
| Source server | `mcp_delivery_data` | Seeded generator, committed synthetic data, read-only MCP server |
| Evals | `evals` | Answer key, golden set, matcher, judge, eval runner, report |

## Invariants & Rules

```mermaid
graph TD
  CLI[cli] --> APP[application]
  CLI --> BOOT[bootstrap]
  BOOT --> APP
  BOOT --> ADP[adapters]
  BOOT --> HK[hooks]
  APP --> DOM[domain]
  APP --> PORTS[ports]
  APP --> AG[agents]
  AG --> DOM
  AG --> PORTS
  HK --> DOM
  HK --> PORTS
  ADP --> PORTS
  ADP --> DOM
  PORTS --> DOM
  DOM --> CON[delivery_contracts]
  SRV[mcp_delivery_data] --> CON
  EVAL[evals] --> APP
  EVAL --> DOM
  EVAL --> CON
```

### AD-1 — Hybrid run paradigm [ADOPTED]

- **Binds:** F2, F3, F4, FR-9, FR-10, FR-23, FR-71
- **Prevents:** an agent skipping, reordering or duplicating Weekly Run steps; the Follow-up Run hard-coding questions that are open by nature.
- **Rule:**
  - The **Weekly Run** is a fixed code pipeline in `application`: load snapshot → compute Fact Registry → analysts (Risk, Finance, Scope) as parallel, independent Agent SDK `query()` calls, each with its own tool allow-list and a structured output schema → merge and link Signals → verification gate (with Citation support verifier) → draft SteerCo Pack and cover message (Pack writer) → verification gate → render → write run. In Phase 2 a Critic step runs before the second gate.
  - The **Follow-up Run** is an orchestrator agent that chooses SDK subagents (`AgentDefinition`) and in-process deterministic tools itself; its answer passes the same verification gate.
  - **DM conversational edits** (FR-23) are single agent calls whose output passes the same gate.
  - No other flow uses a free-running orchestrator.

### AD-2 — Dependency direction [ADOPTED]

- **Binds:** all
- **Prevents:** domain logic leaking into adapters, adapters imported by domain, untestable I/O in calculations.
- **Rule:** Dependencies point as in the diagram above and nowhere else. `delivery_contracts` imports nothing from the project. `domain` imports only `delivery_contracts`. `application`, `agents` and `hooks` reach the outside only through `ports`. Only `bootstrap` constructs adapters. An import-linter contract enforces this in CI.

### AD-3 — Who owns which data [ADOPTED]

- **Binds:** F1, F2, F4, F8, FR-7, FR-8, FR-26, FR-67, FR-73
- **Prevents:** the copilot mutating source data; drafts and finalised outputs mixed; two sources of truth for history.
- **Rule:**
  - **Source data** is generated from a seed by `mcp_delivery_data`, committed, and read by the copilot only through SourcePort (an MCP client adapter). Nothing else writes it.
  - **Run outputs** follow the run lifecycle (AD-14).
  - **Copilot state** (history, Overrides, Corrections, Error Log, edit log, rules) lives only in StatePort (AD-4). It is the single source of truth for history; run folders are outputs, never read back as history.
  - **The answer key** lives under `evals/` and is read only by `evals`. Product agents have no filesystem tools (AD-15) and no path to it.

### AD-4 — State is append-only behind one port [ADOPTED]

- **Binds:** F4, F6, F7, F8, FR-25, FR-26, FR-45, FR-73
- **Prevents:** two modules storing Overrides or history differently; lost originals (G-4); eval runs polluting the DM's history; concurrent-write corruption once the Slack listener arrives.
- **Rule:** One SQLite database per state scope, accessed only through StatePort. A **state scope** is the Program in normal use, and a fresh, throwaway database per (seed, eval repeat) in evals; the held-out seed always gets its own. Overrides, Corrections, Error Log entries, edit-log entries, rule versions, Signal links and run records are inserted, never updated or deleted; current state is derived by query. "Last week" is the latest run record with status `final` in the same scope. SQLite runs in WAL mode with short transactions. Schema changes are numbered plain-SQL migrations; no ORM.

### AD-5 — Numbers come from the Fact Registry [ADOPTED]

- **Binds:** G-7, G-8, F2, F3, FR-10, FR-13–FR-15, FR-39, FR-42
- **Prevents:** LLM-typed figures; figures without provenance; each renderer inventing its own reference syntax; template injection from source text.
- **Rule:**
  - The compute step builds a per-run Fact Registry. Each fact has an ID in the `delivery_contracts` fact namespace (dotted lowercase, e.g. `margin_vs_plan.program`), value (money as `Decimal`), unit, audience (`internal` or `client_safe`), and source references.
  - Agents never write computed quantities in prose; they insert fact tokens of the single form `[[fact:<id>]]`. Literal digits are allowed only in Work Item IDs, verbatim quotes (checked word for word), and structured enum fields such as likelihood and impact (1–5).
  - One domain function resolves fact tokens and formats values for every renderer. Agent and source text is always escaped and never evaluated as a template.
  - The client-safe check uses the fact's audience: an `internal` fact in the SteerCo Pack or send copy fails the gate.
  - Deterministic query tools (Follow-up Run) register their results as new facts. The number check stays as a safety net for DM edits; DM-supplied numbers need the justification of FR-27.

### AD-6 — Signal identity is assigned and linked by code [ADOPTED]

- **Binds:** FR-11, FR-25, FR-50, FR-69, FR-73
- **Prevents:** a Signal "closing" when its evidence grows; distinct Transcript-only Signals merging; distinct Risks in one Workstream merging; the eval matcher disagreeing with the Run Report.
- **Rule:**
  - Every Signal carries anchors: Work Item, Workstream, Milestone, Assumption, Dependency, Transcript utterance and contingency drawdown IDs from the references the agent supplied. Agents never assign Signal IDs.
  - Code assigns a stable `signal_id` when a Signal first appears. One domain **link function** decides whether a new Signal continues an open one: same Signal Category and at least one shared specific anchor (Work Item, Milestone, Assumption, Dependency, utterance or contingency drawdown ID); a shared Workstream anchor links two Signals only when neither has a specific anchor. Linked = ongoing (anchors accumulate); unlinked = new; an open Signal not linked this week = closed.
  - The same link function merges cross-analyst duplicates within a run and is the eval matcher (FR-69). Detection week is the week of the first Signal in a linked chain.
  - Drawdown anchors exist because an unlinked-drawdown Signal (category 7, Story 2.6) is about a drawdown and nothing else.

### AD-7 — Checks: one implementation, enforced at every exit [ADOPTED]

- **Binds:** F7, G-1, G-2, G-5, G-7, G-8, FR-38–FR-48
- **Prevents:** the same check implemented twice with different results; an LLM output reaching the DM unchecked; checks placed where they cannot fire.
- **Rule:** Every check is a pure domain function returning one `CheckResult` type. Each check is enforced at the point that sees the thing it checks:
  - **SDK hooks** for agent tool calls only: tool allow-list, write-path guard, budget and turn limits as backstop to SDK settings.
  - **Adapters** for I/O that code performs: SourcePort marks all source text as untrusted data at load, and flags suspected injections as category 7 Signals (FR-46); TracePort and the logging filter redact personal data and secrets (FR-43); MessagingPort runs the routing, no-money (G-2) and no-people (G-1) checks before any send (FR-48).
  - **The verification gate** in `application` for every LLM output that reaches the DM — analyst Signals, SteerCo Pack, cover message, Follow-up answers and conversational edits: Citation existence and support, Speaker ID, G-1, client-safe (G-7), number check, placeholders, pack style.
  - The revise loop (max 2, then mark unverified) belongs to the pipeline. Every failed check writes an Error Log entry (AD-17) through StatePort.

### AD-8 — Structured outputs and boundary validation [ADOPTED]

- **Binds:** NFR-5, FR-11, all agents
- **Prevents:** code parsing free text; each adapter inventing its own shapes.
- **Rule:** Every agent call returns a Pydantic model defined in `delivery_contracts` or `domain`, enforced through the SDK's structured output option. Every inbound payload (source records, config, LLM output, CLI and Slack actions) is validated into a model at the adapter boundary; invalid records are quarantined and counted, never dropped silently.

### AD-9 — Models are configured per role [ADOPTED]

- **Binds:** FR-44, FR-51, FR-52, all agents
- **Prevents:** model IDs scattered in agent code; unmeasured model swaps.
- **Rule:** Model and effort are set per agent role in configuration and reached only through LLMPort. Starting assignment: analysts on `claude-sonnet-5-5`; Pack writer, Follow-up orchestrator and conversational editor on `claude-opus-5-5`; Citation support verifier on `claude-haiku-5-5`; eval judge from another model family (Mistral). Thinking is never disabled; effort is the cost lever; each run sets a spend cap (`max_budget_usd`). A role's model change counts only after an eval re-run.

### AD-10 — Time and randomness are injected [ADOPTED]

- **Binds:** FR-1, FR-35, FR-67, all tests
- **Prevents:** non-reproducible runs, demo mode unable to simulate weeks, flaky tests.
- **Rule:** No code outside adapters reads the wall clock or global randomness. A `Clock` and a seeded random source are passed in. The generator, runs and tests are reproducible from (seed, clock); LLM outputs are reproducible only through recorded runs (AD-14).

### AD-11 — Configuration per Program, secrets in the environment [ADOPTED]

- **Binds:** NFR-3, NFR-6, FR-12, FR-29
- **Prevents:** thresholds hard-coded in different places; secrets in code, prompts or traces.
- **Rule:** Thresholds (1.5×, 15%, 3 Alerts, risk bands, impact-anchor thresholds for the risk scales, EV crediting rule), Workstreams, sources, recipients and model roles live in one config file per Program, validated by a single schema in `delivery_contracts`. Secrets come only from environment variables listed in `.env.example`, read only in `bootstrap`.

### AD-12 — Prompts and Skills are project files; no storyline leakage [ADOPTED]

- **Binds:** FR-1, FR-49, FR-53, FR-71
- **Prevents:** prompts tuned to the test; inline prompt strings drifting between agents.
- **Rule:** Prompts and Skills (RAID rubric with risk matrix, SteerCo guideline) live as versioned files under `delivery_copilot/agents/`. They may not contain storyline-specific strings from the answer key; a deterministic CI check enforces this. "Frozen" means a tagged commit; the held-out seed runs only against a tagged commit.

### AD-13 — Channels and inbound actions [ADOPTED]

- **Binds:** F4, F5, NFR-8, FR-30, FR-31, FR-33
- **Prevents:** Slack-specific logic spreading into review or Signal code; CLI and Slack applying the same action differently.
- **Rule:** DM review runs in the CLI. Every outbound notification goes through MessagingPort; no component can send to Stakeholders. Every inbound action (CLI review commands; in Phase 2, Slack buttons and threads) is validated into one typed command and handled by the same application handler, whatever the channel. In Phase 2 the Slack adapter is a local Socket Mode listener process sharing the Program's StatePort.

### AD-14 — Run lifecycle and folder contract [ADOPTED]

- **Binds:** F2, F3, F4, FR-17, FR-20, FR-24, FR-26, FR-67
- **Prevents:** stories writing outputs to different places; drafts mutated after finalisation; demo replay drifting from real runs.
- **Rule:**
  - Each run gets `runs/<program>/<run_id>/`, with `run_id` = `<week>-<timestamp>` from the Clock. RunStorePort is the only writer.
  - While a run is in review, drafts live in its `review/` subfolder: each pack version is a new numbered file; manual .pptx edits (Phase 2) are a new version, never an overwrite.
  - On finalisation, RunStorePort writes `final/` (Fact Registry, Signals, Run Report, final pack, send copy, cover message, manifest with hashes) and deletes `review/` (FR-26). `final/` is never modified afterwards.
  - Demo replay runs offline with a replay LLMPort and a recorded StatePort snapshot committed alongside recorded runs; no API keys are needed.

### AD-15 — Agent runtime boundary [ADOPTED]

- **Binds:** all agents, FR-38, FR-46, FR-47
- **Prevents:** agents bypassing validation, fact registration and source marking; product runs picking up the author's Claude Code settings or the BMAD skills.
- **Rule:** Product agents get only explicitly allow-listed in-process tools (wrapping SourcePort, the Fact Registry and deterministic queries); built-in file, shell and web tools are disabled. Agents never connect to the source MCP server directly. Every SDK call sets an explicit system prompt and loads no user or project settings (`setting_sources` empty); Skills are loaded only from the project's own `agents/` folder.

### AD-16 — Effective state for Overrides and Corrections [ADOPTED]

- **Binds:** F4, F5, FR-25, FR-31, FR-73, G-4
- **Prevents:** the Run Report and the SteerCo Pack showing different statuses; Overrides lost when a Signal's key changes.
- **Rule:** Overrides and Corrections target stable IDs (`signal_id`, Risk ID, Workstream ID, CR Candidate ID). One domain function computes effective state from the proposal plus confirmed Overrides and Corrections, in time order. Every renderer (Run Report, pack, digest) renders from effective state, showing the copilot's original next to it. A carried-forward Override lapses when the linked Signal gains a new anchor or its Risk Score changes; the Run Report says so.

### AD-17 — Error Log entry shape [ADOPTED]

- **Binds:** FR-36, FR-45, SM-C3
- **Prevents:** checks, the DM and Tech Leads logging errors in shapes the pattern counter cannot group.
- **Rule:** One Error Log entry model in `delivery_contracts`: error type from a fixed enum (e.g. `wrong_citation`, `wrong_speaker`, `unsupported_claim`, `internal_financial_leak`, `number_mismatch`, `injection_suspected`, `data_defect_missed`), run ID, source refs, found-by (check name or role), and caught-by-check vs caught-by-person. Pattern counting (FR-36) groups by error type plus shared source refs.

## Weekly Run flow

```mermaid
flowchart LR
  S[(Synthetic source files)] -->|MCP, read-only| L[Load and mark source]
  L --> C[Compute Fact Registry]
  C --> A1[Risk Analyst]
  C --> A2[Finance Analyst]
  C --> A3[Scope Analyst]
  A1 --> M[Merge and link Signals]
  A2 --> M
  A3 --> M
  M --> G1{Gate}
  G1 -->|fail, max 2| A1
  G1 --> W[Pack writer]
  W --> G2{Gate}
  G2 -->|fail, max 2| W
  G2 --> R[Render from effective state]
  R --> RV[(runs/.../review)]
  RV --> D[DM review in CLI]
  D --> F[(runs/.../final)]
  D --> ST[(State: SQLite, append-only)]
  M --> ST
```

## Consistency Conventions

| Concern | Convention |
| --- | --- |
| Naming | PRD glossary terms in code (WorkItem, Signal, Override, CRCandidate); no synonyms. Modules and functions snake_case, classes PascalCase. |
| IDs | Source IDs kept as given (e.g. `INT-402`). Fact IDs dotted lowercase from the `delivery_contracts` namespace. `signal_id` assigned by code. `run_id` = `<week>-<timestamp>` from the Clock. |
| Money and time | `Decimal` for money, rounded only at rendering. Timezone-aware datetimes from the Clock. |
| Errors | Specific exception classes per layer; adapters translate external errors into domain errors; a failing source becomes a data-gap entry, not a crash (NFR-4). |
| Logging and tracing | Standard `logging` with structured fields and a redaction filter; every agent call, tool call, hook decision and revision traced through TracePort. |
| Agent input size | Analysts receive the facts and the Work Items, Transcript excerpts and anchors relevant to their role, selected by code, never the whole snapshot (NFR-7). |

## Stack

| Name | Version |
| --- | --- |
| Python | 3.12 |
| Claude Agent SDK (`claude-agent-sdk`) | 0.2.x, exact version pinned (pre-1.0, frequent releases) |
| MCP Python SDK (`mcp`) | 2.x (server class `MCPServer`) |
| Pydantic | 2.x |
| SQLite (stdlib `sqlite3`) | bundled with Python, WAL mode |
| Jinja2 | 3.x, autoescape on |
| python-pptx | 1.0.x, behind ArtifactPort; accepted risk (no release since Aug 2024) |
| Typer | 0.x, exact version pinned |
| Langfuse Python SDK | 5.x, Langfuse Cloud |
| Mistral Python SDK (`mistralai`) | current, eval judge only |
| Slack Bolt for Python (Phase 2) | current, Socket Mode |
| uv, Ruff, mypy (strict), pytest, import-linter, pre-commit, gitleaks | current |

Exact versions are pinned in `uv.lock` when the project is scaffolded.

## Structural Seed

```mermaid
flowchart TB
  subgraph Laptop[Author's machine: local only]
    CLI2[CLI: Weekly Run, Follow-up, review, eval, demo]
    MCP[mcp_delivery_data server]
    DB[(SQLite per state scope)]
    RUNS[(runs/)]
    SLK[Slack listener, Phase 2]
  end
  CLI2 --> ANT[Anthropic API]
  CLI2 --> LF[Langfuse Cloud]
  CLI2 --> MIS[Mistral API: eval judge]
  SLK -. Socket Mode .-> SL[Slack demo workspace]
  GH[GitHub Actions CI] --> CHK[Lint, types, tests, import rules, prompt-leak check, secret scan]
```

```text
src/delivery_contracts/ # shared schemas: source model, IDs, answer key, facts, Signal, Error Log, config
src/delivery_copilot/   # domain, ports, application, agents, hooks, adapters, cli, bootstrap
src/mcp_delivery_data/  # generator, committed synthetic data, read-only MCP server
evals/                  # answer key, golden set, matcher, judge, runner, report
tests/                  # mirrors src/
docs/                   # guidelines, ADRs, operating-model note, build log
runs/                   # run folders; recorded demo runs and state snapshot committed
```

## Capability → Architecture Map

| Capability / Area | Lives in | Governed by |
| --- | --- | --- |
| F1 Synthetic data, answer key | `mcp_delivery_data`, `delivery_contracts`, `evals` | AD-3, AD-10, AD-12 |
| F2 Weekly Run, analysts, Run Report, history | `application`, `agents`, `domain`, renderers, StatePort | AD-1, AD-5, AD-6, AD-8, AD-14 |
| F3 SteerCo Pack, send copy, cover message | `application`, pptx renderer | AD-5, AD-7, AD-14 |
| F4 DM review, Overrides, versions | `cli`, `application`, StatePort, RunStorePort | AD-4, AD-13, AD-14, AD-16 |
| F5 Tech Lead Signals (Phase 2) | MessagingPort, Slack adapter | AD-7, AD-13, AD-16 |
| F6 Standing Rules (Phase 2) | `domain` (check rules), `agents` (instruction rules), StatePort | AD-4, AD-7, AD-12 |
| F7 Guardrails | domain checks, hooks, adapters, verification gate | AD-7, AD-15, AD-17 |
| F8 Evals, traces | `evals`, TracePort, Langfuse adapter | AD-4, AD-6, AD-9, AD-12 |
| F9, F10 Docs, demo | `docs`, `runs`, CLI demo command | AD-10, AD-14 |
| NFR-1/2 Connectors | SourcePort, `delivery_contracts` | AD-2, AD-3 |

## Deferred

- **Exact folder tree inside packages:** ratified by the first story; the base is in `docs/engineering-guidelines.md`.
- **Full database schema:** grows story by story; only AD-4's append-only rule and scopes are fixed.
- **SteerCo .pptx template design:** decided at story writing (PRD Open Question 10).
- **python-pptx replacement:** only if a blocking bug appears; swap the pptx adapter (e.g. the maintained fork power-pptx) without touching other code.
- **Earned Value crediting rule (0/100 vs 50/50):** a config value; default 0/100 until the author confirms.
- **Real-tool connectors (Jira, GitHub, Teams), scheduling (n8n), Metabase:** post-MVP; SourcePort, MessagingPort and `delivery_contracts` are the seams.
- **Real client data:** post-MVP. Append-only state will then need retention and erasure rules (GDPR); decide with the FR-62 readiness checklist.
- **Eval judge provider and Langfuse plan:** Mistral free tier and Langfuse Cloud free tier; revisit if rate limits break the 3× full eval, if training on API data cannot be switched off, or if trace limits are hit.
- **Hosting and deployment:** none in the MVP; revisit only with real Programs.
