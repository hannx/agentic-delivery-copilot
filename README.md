# Agentic Delivery Copilot

A multi-agent delivery copilot on the Claude Agent SDK (Python): it reads a Program's work, budget, staffing and meetings, flags risks, forecasts margin and drafts the SteerCo Pack for the Delivery Manager, who decides and sends. The copilot sends nothing.

> **Synthetic data, fictional company.** Every Program, client, person and project figure in this repository is generated; none comes from a real client or project.

<!--
Owner: to show the demo, record a GIF of at most 30 seconds and at most 10 MB from `copilot demo`
and save it at exactly docs/media/demo.gif, replacing the placeholder. No README edit is needed.
-->
![Weekly Run → Run Report → SteerCo Pack](docs/media/demo.gif)

*Weekly Run → Run Report → SteerCo Pack.*

## What this proves

- **Designing an agentic workflow with clear human/agent boundaries:** code runs the Weekly Run and computes every number, agents read text and judge, and the Delivery Manager decides and sends.
- **Verifying it with evals and guardrails:** evals are scored by code against a seeded answer key ([eval report](evals/report.md)) and a verification gate checks every Claim; real-model eval results are not in yet.
- **Directing an AI coding agent to build it to a quality bar:** Claude Code wrote the code under enforced engineering guidelines and test-driven development.

## Who decides what

```mermaid
flowchart TB
  subgraph ALONE["Copilot acts alone: flags and warns"]
    C1["1 · Technical telemetry<br/>Autonomy: Full<br/>Decides: Tech Lead<br/>Goes to: Tech Lead and developers<br/>Status: Vision"]
    C2["2 · Local burn (Work Item, never a person)<br/>Autonomy: Full (warning)<br/>Decides: Tech Lead<br/>Goes to: Tech Lead<br/>Status: Phase 2 (Epic 8)"]
    C7["7 · Data quality and integrity<br/>Autonomy: Full (flag only; never corrects source data)<br/>Decides: DM<br/>Goes to: Delivery Manager<br/>Status: Built"]
  end
  subgraph PROPOSES["Copilot proposes, the DM decides"]
    C3["3 · Systemic overspend<br/>Autonomy: Analysis for DM only; never sent to the Tech Lead directly<br/>Decides: DM<br/>Goes to: Delivery Manager<br/>Status: Built"]
    C4["4 · Hidden Scope Creep<br/>Autonomy: Candidate collection (draft CR register)<br/>Decides: DM<br/>Goes to: Delivery Manager<br/>Status: Built"]
    C5["5 · Risk Scores, RAG Statuses and RAID<br/>Autonomy: Advisory: proposes, never sets<br/>Decides: DM<br/>Goes to: Delivery Manager<br/>Status: Built"]
  end
  subgraph PEOPLE["Only people: the copilot drafts, the DM sends"]
    C6["6 · Escalation to the client<br/>Autonomy: None: drafts only<br/>Decides: DM<br/>Goes to: Stakeholders, sent by the DM<br/>Status: Built (Stories 5.2–5.7)"]
  end
  ALONE ~~~ PROPOSES ~~~ PEOPLE
  classDef planned stroke-dasharray: 5 5,fill:none
  class C1,C2 planned
```

The copilot proposes; people decide. Each box shows a Signal Category's autonomy, who decides and who receives it; dashed boxes are not built yet. Full RACI, channels and escalation policy: [operating model, section 1](docs/operating-model.md#1-who-decides-what).

<!-- end of first screen -->

## Where it stands

Most of Phase 1 is built and tested with fake models: the Weekly Run and its Run Report, the analysts, the verification gate, Overrides, the Follow-up Run, the SteerCo Pack draft with DM edits and finalisation, the Error Log, the guard hooks, code-scored evals and the cross-family eval judge.

- **Real model runs so far:** the three Weekly Run analysts completed one run on a real model, on one synthetic week (week 5; see [build log, write-up 3](docs/build-log.md#3-a-failed-call-did-not-say-why)).
- **Fakes only so far:** the verification gate's support verifier, the Pack writer, the Follow-up Run and the eval judge.
- **No quality numbers yet:** no eval has called a real model, so none is quoted here; the [eval report](evals/report.md) is code-only.
- **Traces:** the verification gate's catch, revision and re-check read in order in a run's trace, and a checker looks for credentials and personal data before a trace is published; shown with a fake model so far, the real traced run is still to be recorded ([Traces](#traces)).
- **Not built yet in Phase 1:** frozen prompts and the held-out result (Story 7.2).
- **Phase 2:** Slack and Tech Lead Signals (Epic 8), Standing Rules (Epic 9) and the Critic agent (Epic 10).

## How it was built

The author specified the product, the architecture decisions and the evals. Claude Code wrote the code under enforced [engineering guidelines](docs/engineering-guidelines.md) and TDD (a failing test first for every behaviour). Formatting, lint, strict typing, import contracts, a secret scan and the tests with coverage are enforced by pre-commit and CI, so a change that fails a check is not done. Each story, what review caught and every human decision are in the [build log](docs/build-log.md); the product brief, PRD, architecture and epics are in [`_bmad-output/planning-artifacts/`](_bmad-output/planning-artifacts/).

## Read more

- [Operating model](docs/operating-model.md): who decides what, guardrails, weekly rhythm, metrics and business case.
- [Architecture decisions (ADRs)](docs/adr/README.md) and [architecture diagrams](docs/architecture/diagrams.md).
- [Eval report](evals/report.md): code-scored evals against the answer key.
- [Build log](docs/build-log.md): how it was built, what review caught, and the failure catalogue.
- [Command guide](docs/command-guide.md): every command and how to try it with fake models.
- [Traces](docs/traces.md): what a run's trace holds, how to find the gate's revisions in it and how to check it before publishing.
- [Demo](#demo): the offline replay.

## Install and run checks

### Checks

Requires [uv](https://docs.astral.sh/uv/) and [gitleaks](https://github.com/gitleaks/gitleaks) 8.24 or newer (`brew install gitleaks`); CI pins 8.30.1.

```bash
uv sync
uv run pre-commit install
uv run ruff format --check && uv run ruff check && uv run mypy && uv run lint-imports
uv run pytest
uv run python scripts/check_domain_coverage.py coverage.json
```

When running only some tests, add `--no-cov`: the 85% coverage threshold applies to the full suite.

CI (`.github/workflows/ci.yml`) runs the same checks plus a gitleaks scan on every push, with no API calls. Secrets are listed by name in `.env.example`; copy it to `.env` (git-ignored) to run against real services.

### Main commands

Each command is explained in the [command guide](docs/command-guide.md), with fake-model scripts to try most steps without an API key:

- `copilot run`: run a Weekly Run for one week ([Run a week](docs/command-guide.md#run-a-week)).
- `copilot finalise`: make a week final and see trends ([Finalise a week and see trends](docs/command-guide.md#finalise-a-week-and-see-trends)), and finalise its SteerCo Pack, with `copilot justify-number` to keep a figure that differs from its source ([Finalise the SteerCo Pack](docs/command-guide.md#finalise-the-steerco-pack)).
- `copilot override`: override what the copilot proposed ([Override what the copilot proposed](docs/command-guide.md#override-what-the-copilot-proposed)).
- `copilot ask`: ask a Follow-up question ([Ask a Follow-up question](docs/command-guide.md#ask-a-follow-up-question)).
- `copilot edit`: edit the SteerCo Pack in plain language ([Edit the SteerCo Pack in plain language](docs/command-guide.md#edit-the-steerco-pack-in-plain-language)).
- `copilot report-miss`: report an error the checks missed ([Report an error the checks missed](docs/command-guide.md#report-an-error-the-checks-missed)).
- `copilot eval`, `copilot eval-report` and `copilot-judge`: run and report the evals ([Run and report the evals](docs/command-guide.md#run-and-report-the-evals)).
- The synthetic data generator and the read-only MCP server ([Synthetic Program data and the MCP server](docs/command-guide.md#synthetic-program-data-and-the-mcp-server)); a sample SteerCo Pack ([See a sample SteerCo Pack](docs/command-guide.md#see-a-sample-steerco-pack)).

## Architecture

Ports and adapters, with a fixed code pipeline for the Weekly Run and one orchestrator agent for the Follow-up Run. Code computes every number (G-8); the models read text, judge and write prose that points at facts. Dashed boxes and arrows to them are planned, not built; dotted arrows from the hooks mark guards on tool calls.

```mermaid
flowchart LR
  DM([DM]) -->|CLI: run, ask, override, edit,<br/>report-miss, finalise,<br/>justify-number| CLI[copilot CLI]
  SRV[(Read-only MCP server<br/>synthetic Program data)] -->|SourcePort: validate,<br/>quarantine, mark text| L[Load week]
  CLI --> L
  subgraph WR[Weekly Run: code-controlled pipeline]
    L --> C[Compute Fact Registry]
    C --> A1[Risk Analyst<br/>RAID rubric Skill]
    C --> A2[Finance Analyst]
    C --> A3[Scope Analyst]
    A1 & A2 & A3 --> M[Merge and link Signals]
    M --> G{Verification gate}
  end
  G -->|fail: revise, max 2| A1 & A2 & A3 & FU
  G --> RR[(Run Report<br/>runs/.../review)]
  RR -->|DM finalises| FIN[(runs/.../final)]
  CLI --> FU[Follow-up orchestrator]
  FU --> SUB[Subagents: Transcript reader,<br/>Work Item reader]
  FU --> QT[Query tools: results<br/>registered as facts]
  FU --> G
  HK[[PreToolUse hooks: allow-list,<br/>turn limit, write guard]] -.-> A1 & A2 & A3 & FU & SUB
  M --> ST[(State: SQLite, append-only)]
  CLI -->|Overrides, reported misses| ST
  G -->|Error Log| ST
  WR -->|agent and tool calls| LF[Langfuse traces]
  FU --> LF
  EV[Evals: code-scored<br/>against the answer key] -->|reads runs and state| ST
  PW[Pack writer: SteerCo Pack draft]
  SV[Citation support verifier<br/>not yet measured]
  SL[Slack: Tech Lead Digest, Alerts<br/>Epic 8, Phase 2]
  JD[Cross-family eval judge<br/>not yet calibrated]
  G --> PW
  PW --> RR
  SV -->|does the cited text support the Claim| G
  FIN -.-> SL
  JD -->|scores what code cannot| EV
  classDef planned stroke-dasharray: 5 5,fill:none
  class SL planned
```

Where each Agent SDK mechanism lives:

| Mechanism | What it does here | Files |
|---|---|---|
| SDK subagents | The Follow-up orchestrator chooses when to start the Transcript reader and the Work Item reader (`AgentDefinition`, never in the background). Weekly Run analysts are parallel SDK calls with structured output, not subagents. | [`agents/followup.py`](src/delivery_copilot/agents/followup.py), [`application/followup.py`](src/delivery_copilot/application/followup.py), [`followup_orchestrator.md`](src/delivery_copilot/agents/prompts/followup_orchestrator.md), [`followup_transcript_reader.md`](src/delivery_copilot/agents/prompts/followup_transcript_reader.md), [`followup_work_item_reader.md`](src/delivery_copilot/agents/prompts/followup_work_item_reader.md), [`config/programs/PRG-ERP.toml`](config/programs/PRG-ERP.toml) |
| Skills | The RAID rubric (risk matrix and written anchors) is a Skill file in a local product plugin, given to the Risk Analyst. The SteerCo guideline (slide order and writing rules, approved by the owner) is a Skill given to the Pack writer. | [`raid-rubric/SKILL.md`](src/delivery_copilot/agents/runtime/skills/raid-rubric/SKILL.md), [`steerco-guideline/SKILL.md`](src/delivery_copilot/agents/runtime/skills/steerco-guideline/SKILL.md), [`plugin.json`](src/delivery_copilot/agents/runtime/.claude-plugin/plugin.json), [`runtime_dir.py`](src/delivery_copilot/agents/runtime_dir.py) |
| Hooks | A PreToolUse hook checks every tool call against the caller's allow-list, turn limit and write guard; it fails closed and writes the Error Log. The spend cap is checked by code before each call. Only these tool-call guards are SDK hooks; the PRD's Claim checks (F7, FR-66) run in the verification gate (AD-7). | [`hooks/guards.py`](src/delivery_copilot/hooks/guards.py), [`domain/guards.py`](src/delivery_copilot/domain/guards.py), [`application/agent_steps.py`](src/delivery_copilot/application/agent_steps.py) |
| Verification gate | Code checks every Claim (Citations exist, Speaker ID, verbatim quotes, no number written by the model, no person named or judged). A Haiku model then judges whether the cited text supports each Claim code cannot settle. A failing Claim is revised at most twice, then kept as unverified. | [`application/verification_gate.py`](src/delivery_copilot/application/verification_gate.py), [`domain/claim_checks.py`](src/delivery_copilot/domain/claim_checks.py), [`domain/number_checks.py`](src/delivery_copilot/domain/number_checks.py), [`domain/people_checks.py`](src/delivery_copilot/domain/people_checks.py), [`application/support_verifier.py`](src/delivery_copilot/application/support_verifier.py) |
| MCP server | Seven read-only tools over the synthetic data; the answer key is out of reach. The copilot reads it through SourcePort; agents never call it directly. | [`mcp_delivery_data/server.py`](src/mcp_delivery_data/server.py), [`adapters/source_mcp.py`](src/delivery_copilot/adapters/source_mcp.py) |
| Locked-down runtime | Each call: no user or project settings, no built-in file, shell or web tools (only Skill and Agent where a role has Skills or subagents), only the role's in-process tools, JSON-schema output, turn limit and spend cap. | [`adapters/llm_claude_sdk.py`](src/delivery_copilot/adapters/llm_claude_sdk.py), [`agents/toolbox.py`](src/delivery_copilot/agents/toolbox.py) |

Built today: the Weekly Run with its Run Report and SteerCo Pack draft, pack edits, Overrides, finalisation with the send copy, the Follow-up Run, the Citation support verifier (tested with a fake model only, its agreement with the author not yet measured), code-scored evals and the cross-family eval judge (not yet calibrated or run). The SteerCo Pack has been drafted with a fake model only so far. Finalising records the previous actions still open for the next week's pack; new actions agreed in the meeting are not recorded yet. Not built yet: Slack and Tech Lead Signals (Epic 8, Phase 2).

Decisions and their reasons: [five ADRs](docs/adr/README.md). More diagrams: [`docs/architecture/diagrams.md`](docs/architecture/diagrams.md).

## Folder structure

- `src/delivery_copilot/`: the copilot: domain, ports, application, agents (prompts and Skills), hooks, adapters, cli, bootstrap.
- `src/delivery_contracts/`: shared schemas (source data model, answer key, Signal, Error Log, SteerCo Pack).
- `src/mcp_delivery_data/`: the synthetic data generator and the read-only MCP server; the committed development Program (seed 42) is in `src/mcp_delivery_data/data/42/`.
- `config/programs/`: Program configs (`PRG-ERP.toml` is the development config).
- `evals/`: eval runner, code scoring, the eval report (`evals/report.md`), judge rubrics (`evals/rubrics/`) and the cross-family eval judge (`evals/judge/`); answer keys are in `evals/answer_keys/` (seed 42 committed). `evals/golden/` is empty.
- `data/synthetic/`: empty. The generator writes to `src/mcp_delivery_data/data/<seed>/` and `evals/answer_keys/<seed>/`; only seed 42 is committed.
- `tests/`: mirrors `src/`, `evals/` and `scripts/`, plus repository-level checks (secrets, network, import contracts, this README).
- `scripts/`: repository tooling (domain coverage gate, Langfuse smoke check, publish checker, gate revision finder) and the fake-model demo and sample scripts.
- `docs/`: the operating model, ADRs (`docs/adr/`), architecture diagrams (`docs/architecture/`), the build log, the command guide, the demo guide (`docs/demo.md`), the traces guide (`docs/traces.md`), the engineering guidelines, other guides (Run Report sections, adding facts and Signal checks, judge calibration, RAID rubric approval, SteerCo visual standard), research, storylines, the demo GIF slot (`docs/media/`) and the trace screenshots slot (`docs/media/traces/`).
- `_bmad-output/`: BMAD artifacts: planning (brief, PRD, architecture, epics) and the story specs.
- `_bmad/`, `.claude/skills/`, `.agents/skills/`: BMAD method install (Claude Code and Cursor).
- `.github/workflows/`: CI.

## Traces

Every run is one Langfuse trace, redacted before it leaves the process. When the verification gate catches a Claim, the trace shows it in order: the analyst call, a `claim_revision` span with the failing Claim and the checks it failed, the revision call, and a `claim_recheck` span saying whether the revised Claim passed. `copilot run --trace-export DIR` keeps a local copy of the redacted trace; `scripts/find_gate_revision.py` names the spans to open in it, and `scripts/check_publishable.py` checks a trace, a doc or a screenshot for credentials and personal data before it is published. To see it offline with a fake model, run `uv run python scripts/gate_revision_trace.py`. How to record and publish the real trace: [`docs/traces.md`](docs/traces.md).

<!-- owner slot: traces. After a real run with --trace-export, replace the next line with the Langfuse link or the screenshots saved in docs/media/traces/, once check_publishable.py passes on them and every image has had a human look. -->
*The real traced run is not recorded yet.*

## Demo

`uv run copilot demo` replays UJ-1 offline in under 3 minutes, with no API key, network or cost: weekly Run Reports, an Override with a reason, a Follow-up question, pack edits and the finalised SteerCo Pack, all from a committed recording of real model calls. Every line, page and the index at `out/demo/index.html` says it was replayed. The owner records it once with `uv run copilot demo --record` (asks first; worst case USD 25 from the spend caps; the expected cost is lower and not measured yet). Until then, `uv run copilot demo --recording tests/fixtures/demo_fake_recording --allow-fake-model` replays a recording made with a fake model, labelled `FAKE MODEL`. How to record, re-record and run a week live: [`docs/demo.md`](docs/demo.md).
