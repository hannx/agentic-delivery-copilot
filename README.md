# Agentic Delivery Copilot

A multi-agent delivery copilot built on the Claude Agent SDK (Python): reads a program's work items, budget and staffing, finds risks, forecasts margin, drafts the weekly status, and sends nothing without human approval. All data is synthetic.

Status: Phase 1 build. Planning is in `_bmad-output/planning-artifacts/`; the project scaffold and quality gates are in place (Story 1.1).

## Checks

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

## Synthetic Program data and the MCP server

The development Program (seed 42) is committed: its weekly snapshots in `src/mcp_delivery_data/data/42/week-01 ... week-10/`, its answer key in `evals/answer_keys/42/answer_key.json`. Both are byte-identical to a fresh generator run (a test checks this). Every other seed is git-ignored, so held-out data never reaches the repository.

```bash
uv run python -m mcp_delivery_data.generator --seed 42   # regenerate the committed data
uv run python -m mcp_delivery_data.server                # serve seed 42 over MCP (stdio)
uv run python -m mcp_delivery_data.server --seed 7 --data-root DIR   # serve another generated seed
```

`DIR` must contain `<seed>/week-NN/` as written by `generator --seed N --out DIR`, and must not contain the answer key (write it elsewhere with `--answer-key-out`).

The server waits for an MCP client on stdin/stdout. It offers seven read-only tools and nothing else (no resources, prompts or writes): `list_programs`, then `get_program`, `get_work_items`, `get_staffing`, `get_finance`, `get_context` and `get_transcripts`, each taking a Program ID (`PRG-ERP`) and a week (1-10) and returning the Program as known at the end of that week. These operations and their datasets are the source interface in `src/delivery_contracts/source.py`; `tests/test_source_contract.py` checks every source against it. The server refuses a data root that sits inside an `evals` folder, or has an `evals` folder or `answer_key.json` directly in it or anywhere in the served seed folder (any letter case), so the answer key is never reachable through it.

## Run a week

```bash
uv run copilot run --program PRG-ERP --week 3 [--request "Weekly cut"] [--disable-source get_transcripts]
```

This starts a Weekly Run: it reads the Program config, starts the MCP server above, loads and validates the week, and creates `runs/<program>/<run_id>/` with a `run.json` record and the Run Report page `review/run-report.html`. The record holds the run ID (`<week>-<UTC timestamp>`), the request word for word, the valid and quarantined record counts per dataset, any data gaps (operations the source could not answer or that were turned off), the effective source config and the SHA-256 of the canonical JSON of the validated Program config (not of the TOML file, so comments and formatting do not change it). The Run Report opens offline (no external links or scripts), is labelled "Synthetic data, fictional company" and "For the DM only", and has a data-gap notice naming each missing or partial source, its datasets, quarantined record count and the sections it affects. `--disable-source <operation>` (repeatable) turns a source operation off for one run, as does `disabled_operations` in the Program config; see `docs/run-report-sections.md`, which also explains how to add a Run Report section. An unknown Program, a week outside the Program, an invalid config or a blank request stops with one error message and creates no folder.

After code has computed the week's facts and Signals, the run calls three analysts at the same time: the Risk, Finance and Scope Analysts (each a separate model call, sharing the run's spend cap evenly; `run_budget` in the Program config). This needs the Claude Agent SDK and an API key (see `.env.example`). The DM's `--request` is passed to every analyst, marked as the request; an analyst marks what it says in answer. Once all three calls have ended, code merges their Signals with its own: the same finding raised twice (for example a Risk on the Dependency a code Signal already names) becomes one Signal, and every Signal, Risk ID and CR Candidate ID gets its ID once, continuing last final week's IDs. The Run Report shows every Signal by Signal Category with who raised it, its Citations and whether it responds to the request, and the run's duration and cost. An analyst that fails, times out or hits the cap is named in the "Data-gap notice: missing analysis"; the other analysts' Signals are kept. A RAG Status whose data is missing (for example with `--disable-source get_finance`) reads "Cannot assess" with what is missing, whatever the analyst proposed.

Then a verification gate checks everything the analysts said, with code: that every cited Work Item and utterance exists, that a quoted utterance is credited to the person who said it (its Speaker ID), that every text in quotes is word for word in what it cites, that no number was written by the analyst and every fact is known, and that no person is named or judged. A statement that fails goes back to the analyst that wrote it, with what failed, at most twice (and only while the run's spend cap allows). A statement still failing is kept and marked "Unverified" with the reason, where it appears and in the Run Report's "Verification gate" section; every failure is in the Error Log and every revision in the trace. What code cannot settle, whether the cited text really supports a statement written in the analyst's own words, is judged by a small model (Haiku, role `support_verifier`). A statement it rejects goes through the same revisions; one it could not judge is shown as not checked, with the reason. The Run Report calls its verdicts provisional until they are measured against the author's labels, which has not happened yet. The SteerCo Pack's text is checked by code only. Tests and `copilot eval` on a code-only runner make no model call. `copilot eval --seed dev --weeks 1-10 --code-only` leaves the analysts out entirely (no model call, $0); every eval prints, per repeat, its code-scored trap and detail cases: Risk levels and RAG Statuses against the answer key (with the 12-bugs-10-cosmetic Red trap), CR Candidates found per source type, data defects found per type, the Tax API misattribution at the verification gate and each seeded prompt injection. Cases that need analyst output read "not assessed (code-only run)" on a code-only eval; with 2 or more repeats a Risk stability summary follows.

A run with analyst calls then drafts the **SteerCo Pack** and its cover message, under what is left of the spend cap, and saves them as version 1 in `review/pack/`: the pack as JSON, the .pptx to review and the cover message text. Before the DM sees the draft, code checks every text in it and sends failing text back to the Pack writer at most twice. The Run Report's "SteerCo Pack" section lists what is still open, by slide. If a pack call fails, stops or the cap is reached, the run still completes and says what is missing. Code-only and eval runs draft no pack. No source holds the SteerCo date, so it is counted from the end of the week (`[steerco]` in the Program config).

## Finalise a week and see trends

```bash
uv run copilot finalise --run <run_id> [--program PRG-ERP] [--runs-dir DIR]
```

Each completed run is recorded in an append-only SQLite database per Program, `runs/<program>/state.sqlite3` (git-ignored with `runs/`): the run, its Signals with their status and every fact, exactly. Nothing in it is ever changed or deleted (its tables refuse UPDATE and DELETE). `copilot finalise` makes a run in review final: it writes `runs/<program>/<run_id>/final/` with the Run Report page, `fact-registry.json`, `signals.json` and a `manifest.json` holding the SHA-256 of each file (all read-only), deletes `review/`, and records the run as final. It refuses an unknown run, a run already final, a second final run of the same week (naming the first) and a run made before its previous week was finalised (start a new run of that week). Without `--program` the Program is found from the state databases.

The next run compares itself with the **previous final week** (the latest final run of an earlier week) and `copilot run` prints which one, or "No previous final week: no trends yet." Its Run Report gains two sections: **Signal status**, where a Signal raised again keeps its ID and is `ongoing`, a new one is `new` and one no longer raised is `closed` (the week in a Signal ID is the week it was first detected); and **Trends**, which shows Margin vs Plan, forecast margin, burn and the EVM figures, then burn per Workstream, last final week and now, with the change.

## Override what the copilot proposed

```bash
uv run copilot override rag-status --run <run_id> --target WS-FIN --status Red --reason "Cutover rehearsal slipped"
uv run copilot override risk-score --run <run_id> --target <Risk ID> --likelihood 2 --impact 3
uv run copilot override false-positive --run <run_id> --target <Signal ID>
uv run copilot override cr-candidate --run <run_id> --target <CR Candidate ID> --decision accepted
```

While a run is in review, the DM can override four kinds of proposal, each by its ID: a RAG Status (Workstream or Milestone ID), a Risk Score (Risk ID; code computes the score as likelihood times impact), a Signal (dismissed as a false positive) and a CR Candidate (accepted or rejected). Every Override needs a reason: without `--reason` the command asks for one, and an empty answer records nothing. Each Override is stored, append-only, in the Program's state with the copilot's original, the DM's value, the reason, her role (Delivery Manager), the time and its direction (softening, hardening, unchanged or not comparable, worked out by code). The Run Report's **Overrides (DM review)** section at the top of `review/run-report.html` is updated at once: the original next to the DM's value with the reason, the count of directions, and the IDs that can be overridden. The other sections keep showing the copilot's proposals. A target that is not in the run is refused with the valid IDs; a final run, an unknown run and a page made before this feature are refused too, and nothing is recorded.

Overrides carry forward: when the week is finalised, the next week's run shows them as "Carried from final week N", unless the evidence changed (the Signal gained an anchor, the Risk Score range changed, the copilot's RAG proposal changed, or the item is gone); then the page lists the Override as lapsed with the reason.

To try this without an API key, run a week with canned (fake) analyst outputs, then follow the commands it prints (runs go to `runs/demo`).

```bash
uv run python scripts/demo_fake_run.py --week 5
```

## Ask a Follow-up question

```bash
uv run copilot ask --run <run_id> "Which 20% of SKUs block 80% of UAT scenarios?" [--program PRG-ERP] [--runs-dir DIR]
```

The DM can ask a question about a recorded week, in review or final, without re-running the Weekly Run. A **Follow-up Run** reads the same week again through the source (it refuses if the dataset counts or data gaps no longer match the run), and the Follow-up orchestrator (Opus, role `followup_orchestrator`) answers it. It may call the query tools, which compute rankings and sums in code and register every number as a new fact, and start two SDK subagents on Sonnet: the **Transcript reader** (`find_utterances`) and the **Work Item reader** (`find_work_items`, `work_items_blocked_by_dependency`). Each reads a capped slice of the week, marked as untrusted data. Models, tools, subagents and turn limits come from `[model_roles.roles.followup_orchestrator]` in the Program config. The guard hook checks every tool call against the allow-list of whoever makes it (orchestrator or subagent). Only the two configured subagents can be started, on their configured models and never in the background. Each Follow-up Run has its own spend cap: the `run_budget` of the Program config, checked before the call and before each revision round. The turn limits apply too.

The answer is a list of Claims, each with at least one Citation and every number written as a fact token. It goes through the same verification gate as the analysts: a failing Claim is sent back at most twice, then kept and shown as unverified with the reason, and each failure is an Error Log entry under the Follow-up ID (`fu-<UTC timestamp>`). The CLI prints each Claim with its values filled in by code and the path of the **Follow-up Run Report**, `runs/<program>/<run_id>/followups/<followup_id>/followup-report.html`, written next to `followup.json`. That folder sits beside `review/` and `final/`, so a final run's `final/` folder never changes. The question, the answer and the new facts are recorded, append-only, against the run in the Program's state. A later Follow-up of the same run reuses those facts. If the model call fails or stops, the Follow-up is still recorded and its page says why, and the command exits with 1.

To try it without an API key, run a demo week, then ask with a fake orchestrator that calls the real SKU ranking tool:

```bash
uv run python scripts/demo_fake_run.py --week 5
uv run python scripts/demo_fake_followup.py --run <run_id> "Which SKUs block most UAT scenarios?"
```

## Report an error the checks missed

```bash
uv run copilot report-miss --run <run_id> --type wrong_speaker --item TR-05-2-U02 --note "The vendor lead said this, not the client" [--program PRG-ERP] [--runs-dir DIR]
```

When the DM finds an error the checks did not catch, on a run in review or a final one (errors are often found after SteerCo), she logs it in the Error Log. `--type` is one of the error types a person can see: `wrong_citation`, `wrong_speaker`, `unsupported_claim`, `internal_financial_leak`, `number_mismatch`, `injection_suspected`, `data_defect_missed`, `person_named`, `person_evaluated`. `--item` is the affected record, Signal, Review Item or fact, by its ID; the week is read again from the run's source to check the item is one the run knows (and refused if the source changed). Without `--note` the command asks for one, and an empty answer records nothing. The entry is appended to the Program's state with `caught_by = person` and `found_by = Delivery Manager` (her role, never her name); nothing in the run folder changes. Because report-miss reads the run's week again, it is refused if the source cannot be reached or no longer gives the week the run recorded. Any refusal prints one `Error:` line and records nothing.

`copilot eval` then prints, after the repeats, `Errors caught by people, missed by checks (SM-C3): N` with the count per error type, and keeps it as `human_caught` in `result.json`. It reads the DM's state under `--runs-dir` (default `runs/`); it never writes an entry and creates no state. The count covers every miss reported for the Program, not only the weeks the eval ran. To see it with the demo week:

```bash
uv run python scripts/demo_fake_run.py --week 5
uv run copilot report-miss --runs-dir runs/demo --run <run_id> --type wrong_speaker --item TR-05-2-U02 --note "..."
uv run copilot eval --seed dev --weeks 5-5 --code-only --runs-dir runs/demo
```

`uv run copilot eval --seed dev --smoke` is the cheap breakage check: code picks from the answer key the one week that holds the Scope Creep storyline, the Tax API misattribution trap and an injection seeded that week (week 8 on the dev seed), runs it once in a fresh scope against its own spend cap (`[spend] smoke_eval_max_usd` in `evals/eval_config.toml`), after the usual estimate and confirmation, and prints only catalogue evals 1, 4, 5 and 7 (which storylines listed that week were raised, CR Candidates, attribution, the injection). It always runs once: it refuses `--weeks` and `--repeats` above 1. Add `--code-only` to run it for $0. Its `result.json` holds the smoke week under `smoke` and an empty `summary`. Every other eval ends with a "Scores to quote" section: each score that depends on the model is shown as its median and min-max over the repeats, and scores code alone decides are computed once. A score from fewer than 3 runs is flagged "needs three runs before it counts" when its median is within 10% of its threshold, relative to the threshold (|score − threshold| ≤ 10% of the threshold; for precision 0.80 that is 0.72–0.88). The same summary is kept as `summary` in `result.json`.

`uv run copilot eval-report` writes the eval report, `evals/report.md`, from the stored results under `eval_runs/` (`--eval-root` to read elsewhere, `--output` to write elsewhere). It calls no model and needs no API key. Every number in it comes from a stored `result.json` or the dev answer key; every eval number links to the section of the eval it comes from, with its trace or `no trace`, and the golden-set counts come from the answer key. Labels name their unit: a week listing is one expected item in one week that lists it, so recall and the not-found counts use week listings while the golden set counts each seeded case once. Per seed it quotes the latest full eval that called the model, or, if none did, the latest code-only one (and then says that seed's quoted eval is code-only). It holds the headline metrics (dev next to held-out, which reads "not run yet" until prompts are frozen in Story 7.2), lead time per storyline, repeats, judge calibration ("not run yet" until the owner has labelled examples), cost per run and per layer, the Follow-up case, errors caught by people, known failures, the trap and smoke cases, matcher changes (from `evals/matcher_changes.json`), how the golden set is seeded, limitations and one section per eval. An unreadable `result.json` is skipped and listed. The same stored results always give the same file. Eval folders are git-ignored and each eval gets a new ID, so the committed report cites a local eval; a code-only eval gives the same numbers every time. To refresh the committed report run `uv run copilot eval --seed dev --weeks 1-10 --code-only` and then `uv run copilot eval-report`.

`uv run copilot-judge` is the eval judge: a Mistral model that scores from 1 to 5 what code cannot (does the cited text support a statement, is a Risk well described, the tone). It is its own command because product code can never reach it. `collect` picks examples from stored agent output, `label` lets the author score them, `verifier` measures how far the copilot's own support verifier (Claude) agrees with those labels, `calibrate` measures how far the judge agrees with the author (quadratic-weighted Cohen's kappa) and `score` scores a stored eval. Scores pass or fail only where kappa is at least 0.6 on at least 15 labelled examples. Not run yet: the steps, time and cost are in [`docs/judge-calibration-guide.md`](docs/judge-calibration-guide.md).

## See a sample SteerCo Pack

```bash
uv run python scripts/sample_steerco_pack.py
```

This writes `out/steerco-sample.pptx` (git-ignored; `--out` writes elsewhere) from a hand-built synthetic pack; no model is called and no run is read. The pack renderer (Story 5.2) turns a structured pack, the run's facts and the effective state after the DM's Overrides into a 16:9 deck on a fictional template, *Quillmere Partners*, built in code from [`docs/steerco-visual-standard.md`](docs/steerco-visual-standard.md). Slides follow the FR-18 order: the Change requests slide is dropped when there is none, and Previous actions move right after the Agenda when one is overdue. Every content slide has the source and as-of date on the left of its footer and its page number on the right. Each number is a computed fact or an effective value (an unknown fact shows a Lilac `[Missing figure]` placeholder), each Claim is followed by its Citation in small grey brackets, an unverified Claim by `[Unverified]`, and an overridden status by the copilot's original. The same inputs always give the same file. The readiness checks and the final and send-copy versions come in later stories of Epic 5.

```bash
uv run python scripts/sample_pack_draft.py
```

This shows the Pack writer (Story 5.3) at work with a fake model: no model is called and no API key is read. It writes `out/steerco-draft.pptx` and prints the open items and the presenting notes per slide. The Pack writer (Opus, with the `steerco-guideline` Skill) drafts the pack in two calls: first the core slides (Executive summary, Decisions, Milestones, Risks, Change requests, and the Cover notes), which make a complete pack on their own, then Budget, Actions and Appendix. It sees only client-safe facts and the effective values after the DM's Overrides, and writes every number as a fact token. Code adds what the model never writes: the previous actions from the last final pack and a Benefits and KPIs placeholder. Code lists every open item for the DM (each bracketed placeholder such as `[Owner]` or `[€__]`, a missing owner, a figure that does not resolve, an ID the run does not know, an action title over 15 words) and checks that every fact token resolves. `--core-only` skips the second call, so Budget, Actions and Appendix become placeholders and the pack still renders. The presenting notes stay in the draft until Story 5.7 puts them in the speaker notes.

The output ends with the cover message the DM sends with the pack (Story 5.4). A third Pack writer call, with its own spend cap and the `cover_message` prompt, drafts three Executive Summary bullets (where we are on plan, where we need your help, what to approve) from the drafted Executive summary, decisions and risk asks. Code puts the slide's statuses (each Workstream's or Milestone's effective status after Overrides) at the start of the first bullet, replaces each fact token by its value and writes the note as plain text with no Citations. It lists any placeholder as an open item and checks that the note uses only the slide's client-safe figures, types no digit or line break of its own and writes no RAG word, then prints "Cover message check passed". The bullets also pass through the client-safe and number checks of Story 5.5, and the script prints that result too.

```bash
uv run python scripts/sample_pack_checks.py
uv run python scripts/sample_pack_checks.py --stubborn
```

This shows the pack's client-safe and number checks (Story 5.5, FR-42) with a fake model: no model is called. The sample run's facts here also hold an internal figure, the margin vs plan, and the fake Pack writer's first draft says it out loud in a speaker note. Code checks every text a client would read (slide text, table cells, so-whats and presenting notes): the client-safe check fails on an internal fact token, a typed number equal to an internal figure (to rounding, money with money, percent with percent), or an internal term such as margin, contingency, actual cost, rate card or CPI ("cost of delay" and "etc." stay allowed); the number check fails on any typed number that equals no fact, and shows the pack value next to the nearest client-safe source value; dates and IDs are not numbers. The failing text goes back to the part of the Pack writer that wrote it, at most twice, and the whole draft is checked again after each round. The script prints each attempt's failures, the Error Log (one entry per failed check per attempt) and what is left unverified: by default the revision fixes the leak; with `--stubborn` the model keeps it, so the note stays in the draft as an `unverified` open item for the DM, with three Error Log entries. Text written by code (previous actions, the Benefits placeholder) is never sent back to the model. Charts are drawn by code from facts (the pack model holds no chart text), so these checks cover every text the model writes. The same checks run on the cover message's three bullets: a failure there is not revised but stays in the note as an `unverified` open item; evals 8 and 9 (`evals/pack_scoring.py`) count leak attempts, long action titles and placeholders against invented numbers.

## Finalise the SteerCo Pack

```bash
uv run copilot finalise --run <run_id>
uv run copilot justify-number --run <run_id> --location <where> --value "<pack value>" --reason "<why>"
uv run python scripts/sample_pack_finalise.py
```

For a run with a SteerCo Pack, `copilot finalise` first checks the latest version (Story 5.7, FR-20, FR-27) and refuses until it is ready. It lists every failure at once, with its slide, its place and the command that fixes it: a placeholder or missing owner, a wrong Citation or Speaker ID, an internal figure, a Claim without evidence, an Override without a reason, a style rule, a number that differs from its source, or a cover message that does not match the Executive summary. Nothing is written or deleted until every check passes. The DM can keep a number that has no source with `copilot justify-number`: the source value, the pack value, the reason, the role and the time are recorded like an Override and stay on the Run Report. An internal figure can only be removed.

When the pack is ready, `final/` also holds `steerco-pack.pptx` (no Citation on any slide: each one moves to the speaker notes beside its text), `steerco-pack-send-copy.pptx` (the same slides with the presenting notes only, nothing internal anywhere in the file), `cover-message.txt` and `edit-log.json`. Finalising calls no model and sends nothing: the DM sends the send copy. The demo runs the real pipeline with a fake model under `out/pack-finalise/`: a refusal with its list, the commands that fix it, then the final folder.

## Edit the SteerCo Pack in plain language

```bash
uv run copilot edit --run <run_id> "Shorten the first decision title" [--program PRG-ERP] [--runs-dir DIR] [--config-dir DIR]
uv run python scripts/sample_pack_edits.py
```

The DM changes the pack draft by asking for it (Story 5.6, FR-23, FR-26). `copilot edit` makes one call to the conversational editor (Opus, by the Program config) with the client-safe facts, the latest version's text marked as untrusted data and the DM's request in its own markers. The editor returns a short summary and text replacements, each naming a block by its location (`decisions[0].title`, `notes.risks[0]`). Code applies them: only the text of existing slide text, table cells, Claims, notes, owners and the cover message, and a Claim's Citations, can change, so an unknown location or an edit that changes nothing is refused and nothing is written. Code checks each changed block and writes the next version anyway, printing one warning per kind and location: internal financials, a number not from source, an uncited Claim (no Citations, or a fact token it does not cite), a failed Citation, people, internal-ID or quote check, or a new bracketed placeholder; each failed check also writes an Error Log entry. The command prints each changed location with its old and new text, the warnings, the file of every version and the edit log's counts.

Each version is the pack model as JSON, `review/pack/steerco-pack-v<n>.json` (pack, notes, cover message, cut slides), with its .pptx and cover message text beside it, created once and never overwritten; earlier versions stay. The edit log lives in the Program's state database, append-only, one row per version (v1 "first draft", then one per edit) with the run, the version, a summary with no slide text (code replaces a summary that has a digit, a fact token, a quote mark or four words of the pack with `edited <locations>`), the changed locations, the warning kinds and the time; it gives the version count and the edits per pack (SM-7) and survives finalisation. The Weekly Run saves version 1. The demo saves the Pack writer's sample draft as version 1, applies a clean edit (version 2) and an edit that writes the margin into a speaker note (version 3, with an internal-financials warning and an Error Log entry), then prints the edit log. No model is called and no API key is read.

Program configs live in `config/programs/<program_id>.toml` (Workstreams, source, thresholds, risk bands, Earned Value rule, model per agent role); `config/programs/PRG-ERP.toml` is the development config. `--runs-dir DIR` writes run folders under `DIR` instead of `runs/` (git-ignored), and `--config-dir DIR` reads Program configs from `DIR`.

## Architecture

Ports and adapters, with a fixed code pipeline for the Weekly Run and one orchestrator agent for the Follow-up Run. Code computes every number (G-8); the models read text, judge and write prose that points at facts. Dashed boxes and arrows to them are planned, not built; dotted arrows from the hooks mark guards on tool calls.

```mermaid
flowchart LR
  DM([DM]) -->|CLI: run, ask, override, edit,<br/>report-miss, finalise| CLI[copilot CLI]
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

Built today: the Weekly Run with its Run Report and SteerCo Pack draft, pack edits, Overrides, finalisation with the send copy, the Follow-up Run, the Citation support verifier (tested with a fake model only, its agreement with the author not yet measured), code-scored evals and the cross-family eval judge (not yet calibrated or run). The SteerCo Pack has been drafted with a fake model only so far. Finalising records the previous actions still open for the next week's pack; new actions agreed in the meeting are not recorded yet. Not built yet: Slack and Tech Lead Signals (Epic 8, Phase 2) and the offline demo replay (Story 7.1).

Decisions and their reasons: [five ADRs](docs/adr/README.md). More diagrams: [`docs/architecture/diagrams.md`](docs/architecture/diagrams.md).

## Layout

- `docs/research/` — technology research (input to the brief)
- `_bmad/`, `.claude/skills/`, `.agents/skills/` — BMAD method install (Claude Code and Cursor)
- `_bmad-output/` — BMAD artifacts: brief, PRD, architecture, stories
- `src/delivery_contracts/` — shared schemas (source data model, answer key, Signal)
- `src/delivery_copilot/` — domain, ports, application, agents, hooks, adapters, cli, bootstrap
- `src/mcp_delivery_data/` — custom MCP server over synthetic data
- `data/synthetic/` — generated delivery data
- `evals/` — answer key, golden dataset, rubrics, eval runner
- `tests/` — mirrors `src/` and `evals/`
- `scripts/` — repository tooling (domain coverage gate, Langfuse smoke check, fake-analyst demo run)

## Demo

`uv run copilot demo` replays UJ-1 offline in under 3 minutes, with no API key, network or cost: weekly Run Reports, an Override with a reason, a Follow-up question, pack edits and the finalised SteerCo Pack, all from a committed recording of real model calls. Every line, page and the index at `out/demo/index.html` says it was replayed. The owner records it once with `uv run copilot demo --record` (asks first; worst case USD 25 from the spend caps; the expected cost is lower and not measured yet). Until then, `uv run copilot demo --recording tests/fixtures/demo_fake_recording --allow-fake-model` replays a recording made with a fake model, labelled `FAKE MODEL`. How to record, re-record and run a week live: [`docs/demo.md`](docs/demo.md).
