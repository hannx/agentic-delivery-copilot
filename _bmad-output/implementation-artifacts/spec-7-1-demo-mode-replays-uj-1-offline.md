---
title: 'Story 7.1: Demo mode replays UJ-1 offline'
type: 'feature'
created: '2026-12-06'
status: 'done'
baseline_revision: '756e2034ce59f765b4b137dee6c626e24a45201b'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/engineering-guidelines.md'
warnings: ['oversized']
deferred:
  - summary: >-
      Replay reports zero cost, so a recording whose spend cap stopped a revision would replay that revision and miss.
    evidence: |-
      agent_steps checks spend before each revision; ReplayLLM traces no cost. The verify replay at record time catches it (recording not kept, paid calls stay in the cache), so nothing wrong is committed. Fix: store each call's cost in its record and report it on replay.
    location: >-
      src/delivery_copilot/adapters/llm_recording.py
    severity: medium
  - summary: >-
      Tool calls that run in parallel inside one model call are replayed in journal order; side effects that depend on order could differ.
    evidence: |-
      Unverified. It would settle by checking whether QuerySession fact IDs depend on registration order. Content-derived IDs make it harmless; any drift is caught by the verify replay at record time.
    location: >-
      src/delivery_copilot/adapters/llm_recording.py
    severity: medium (unverified)
  - summary: >-
      The demo regenerates outputs with current code from recorded answers; the PRD wording reads as committed outputs of real runs.
    evidence: |-
      Recorded answers are committed and every replayed output is labelled. A change to code-only rendering is not a replay miss, so replayed pages can differ from what the real run showed. Option: commit the recording-time run folders too and compare.
    severity: medium
  - summary: >-
      Replayed Run Report pages say "Run cost: No agent calls (code-only run): USD 0" for weeks with replayed agent calls.
    evidence: |-
      Reported by the implementer; the page banner says the run was replayed, but the cost line is misleading. Fix together with storing call cost in records.
    location: >-
      src/delivery_copilot/domain/report_section_* (Run cost line)
    severity: medium
  - summary: >-
      The under-3-minutes timing and the real-model record path are proven only with the fake-model recording.
    evidence: |-
      No real recording exists yet. CI runs the default CLI path with timeout 180 on the fake recording; the owner's first --record run is the first real check (verify replay included).
    severity: medium (unverified)
---

<intent-contract>

## Intent

**Problem:** A hiring manager must see UJ-1 (weekly Run Reports, a Follow-up Run, the DM's review with an Override, finalisation of the SteerCo Pack) in under 3 minutes with no API key, network or cost. No real recordings exist yet; the owner records them once after this story (FR-67, AD-14).

**Approach:** One scripted demo (`copilot demo`) runs the real commands on a simulated clock, with model calls answered by the replay LLMPort from a committed recorded location (`runs/demo-recorded/`: manifest, call records, StatePort snapshot). The same script, run with `--record`, makes the real calls through the recording LLMPort, verifies the recording by replaying it, scans it for leaks, then writes it there.

## Boundaries & Constraints

**Always:**
- The demo script: snapshot = weeks 1-3 code-only and final; then week 4 Weekly Run (analysts, no pack), a RAG-Status Override with a reason, finalise; week 5 Weekly Run (analysts and pack), a Follow-up question, an Override, scripted edits (plus any `--edit` the owner adds), finalise. Each step starts at a fixed simulated time; the clock ticks one second per reading. Hooks of a recording run read their own clock, so record and replay read the main clock identically.
- The manifest stores every step as done (run IDs, Override target and status chosen from the run's Review Items, edit requests) and its origin: `real-model` or `fake-model`. Replay follows the manifest, never re-chooses.
- A recorded call also records the product tool calls made inside it (name, arguments); replay re-runs them, so facts a query tool registered exist again. Old records without tool calls stay valid.
- Every replayed output is labelled: CLI lines say `recorded` (or `FAKE MODEL` for a fake-model recording), each HTML page in the output gets a visible banner, and the output root gets an index page saying where each output landed.
- A replay miss stops the demo with exit 1 naming the step, the role and the input key, and how to re-record.
- `--record` and `--live` need `ANTHROPIC_API_KEY` present (checked, never printed), state the worst-case cost from the spend caps and ask before any call unless `--yes`.
- Before the recorded location is replaced: a full replay of the new recording passes, and every file written has no secret value, credential shape, email or phone (the existing `Redactor`, without name pools: names are the fictional pools) and no home-folder path.
- Recording reuses calls already recorded (committed location, and a git-ignored cache of a failed attempt), so a re-recording pays only for changed calls.
- Fake-model recordings live only under `tests/`, are regenerated by a script, and replay only with `--allow-fake-model`.

**Never:** a real model or network call in tests; reading or printing a key; a silent fallback from replay to a model; fake output presented as recorded real output; touching `sprint-status.yaml` or `wave-plan.md`; editing the top of `README.md`.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|---|---|---|---|
| Replay | `copilot demo`, recordings committed, no keys | All steps run, each output path printed with `recorded`, index page, under 3 min | exit 0 |
| Not recorded yet | `copilot demo`, no manifest | Message: nothing recorded yet, how to record (docs/demo.md) | exit 1, nothing written |
| Fake recording | `--recording <tests dir>` without `--allow-fake-model` | Refused: fake-model recording | exit 1 |
| Drift | A prompt changed since recording | Stops naming step, role, key and the re-record command | exit 1 |
| Record, no key | `--record`, key absent | Says the key is needed | exit 1, no call |
| Record, declined | key present, answer no | Nothing spent, nothing written | exit 1 |
| Pack not ready | real pack fails readiness after edits | Lists failures, says to re-run with `--edit "..."`; paid calls kept in the cache | exit 1, committed location unchanged |
| Leak found | a written file holds a home path or key shape | Names file and kind; committed location unchanged | exit 1 |
| Live | `--live --week 5`, key present, confirmed | Builds weeks before code-only, runs week 5 for real under the normal cap and timeout | exit 0 |

</intent-contract>

## Code Map

- `src/delivery_copilot/adapters/llm_recording.py` -- `CallRecordStore`, `RecordingLLM`, `ReplayLLM`: add tool-call journal (ContextVar + wrapped `SdkMcpTool` handlers), `tool_calls` in the record, replay re-runs them; reuse-before-record.
- `src/delivery_copilot/bootstrap/llm.py` -- `build_llm_port`: record mode journals tools; replay passes tools to `ReplayLLM`.
- `src/delivery_copilot/adapters/clock.py` -- add `SimulatedClock` (set to a step time, +1 s per reading).
- `src/delivery_copilot/bootstrap/weekly_run.py` -- `run_weekly`, `finalise_weekly`, `override_weekly` (all take `runs_dir`, `clock`, `source_factory`, `llm_factory`); `RECORDINGS_FOLDER`.
- `src/delivery_copilot/bootstrap/followup.py` `ask_weekly`; `bootstrap/pack_edit.py` `edit_pack_weekly` -- same injection points.
- `src/delivery_copilot/bootstrap/tracing.py` -- `SECRET_ENV_NAMES`, `build_tracer`.
- `src/delivery_copilot/domain/redaction.py` -- `Redactor(names, companies, secrets)` reused for the leak scan.
- `SqliteState.review_items(program_id, run_id)` -- Review Items for choosing the recorded Override; state stores folder names, not absolute paths, so a runs root can be copied.
- `scripts/demo_fake_run.py`, `scripts/demo_fake_followup.py`, `scripts/sample_run_pack.py` -- canned fake outputs reused for the fake-model recording.
- `src/delivery_copilot/cli/main.py` -- `create_app` gains `demo` collaborator; `cli/` may not import adapters.
- Import rules: product never imports `mcp_delivery_data` (demo uses `build_source`, tests inject the in-process source).

## Tasks & Acceptance

**Execution:**
- `src/delivery_copilot/adapters/llm_recording.py` -- tool journal, `tool_calls`, replay re-run, reuse store -- replay must reproduce tool side effects.
- `src/delivery_copilot/adapters/clock.py` -- `SimulatedClock` -- deterministic run IDs.
- `src/delivery_copilot/domain/demo.py` -- manifest and step models, origin, Override choice from Review Items, leak scan over text -- pure rules.
- `src/delivery_copilot/bootstrap/demo.py` -- script runner (snapshot, steps), replay, record (staging, verify, scan, cache), live week, labels and index -- composition root.
- `src/delivery_copilot/cli/demo.py` + `cli/main.py` -- `copilot demo [--record|--live] [--edit] [--week] [--yes] [--out] [--recording] [--allow-fake-model]`.
- `scripts/record_fake_demo.py` + `tests/fixtures/demo_fake_recording/` -- fake-model recording for tests and CI.
- `tests/...` -- unit tests per module; end-to-end replay of the fake fixture through the CLI app with a timing assertion (< 180 s); hygiene scan of the fixture.
- `.github/workflows/ci.yml` -- `demo-replay` job, no secrets, `timeout 180`: real recording if committed, else the fake one with a plain warning.
- `.gitignore` -- commit `runs/demo-recorded/`, ignore the recording cache.
- `docs/demo.md`, `README.md` (short Demo section near the end) -- procedure, cost, re-recording.

**Acceptance Criteria:**
- Given the fake fixture, when the CLI replays it with `--allow-fake-model` and no keys, then every step runs, every output line is labelled, and it takes under 180 s.
- Given a recording whose prompt no longer matches, when replayed, then exit 1 names step, role and key.
- Given a fake inner model, when `--record` runs, then the recorded location holds manifest, records and snapshot, passes the leak scan and replays without a miss.

## Spec Change Log

## Review Triage Log

### 2026-12-07 — Review pass
- verdicts: 43 findings — high 0, medium 17, low 21, false 3, maybe-false 2
- findings:
  - `[medium]` `[patch]` Intent: real-model record branch untested — added a record_demo test with no inner model, every call reused.
  - `[maybe-false]` `[defer]` Intent: timing never checked on a real recording / clean clone — no recording exists; CI times the default path on the fake one.
  - `[low]` `[reject]` Intent: other drift paths not asserted to name the call — they are wrapped with the step name; the main miss path is tested.
  - `[medium]` `[defer]` Intent: outputs are regenerated, not committed outputs of real runs — deferred with an option.
  - `[medium]` `[patch]` Intent: only worst-case cost given — docs now say the expected cost is unmeasured and lower, and where the real cost shows.
  - `[low]` `[reject]` Intent: live week time not measured — uses the normal guarded port, timeout and cap of `copilot run`.
  - `[false]` `[reject]` Intent: CI green with a warning before recording — matches "says so plainly"; a miss still fails.
  - `[false]` `[reject]` Intent: leak scan — matches the intent.
  - `[medium]` `[patch]` Blind: --record deletes any target and swaps non-atomically — refuses non-recordings; old moved aside and restored on failure.
  - `[medium]` `[patch]` Blind: fake regeneration reuses stale answers — reuse=False for the fake script; docs say how to force a re-pay.
  - `[medium]` `[patch]` Blind: replay ignores tool results — is_error recorded and compared on replay.
  - `[maybe-false]` `[defer]` Blind: parallel tool call order — settle by checking whether fact IDs depend on order.
  - `[low]` `[patch]` Blind: leak scan misses JSON-escaped and forward-slash Windows paths, and file names — regex extended, relative paths scanned.
  - `[medium]` `[patch]` Blind: SQLite -wal/-shm committed — checkpointed copy without side files; immutable read in scan; gitignored.
  - `[medium]` `[patch]` Blind: staleness test ignores snapshot — compares snapshot files and SQLite rows.
  - `[medium]` `[patch]` Blind: paid live output wiped by next replay; gate lines unlabelled — out/demo-live; [live]/[recording] prefixes.
  - `[low]` `[patch]` Blind: option combinations silently ignored — refused with DemoError.
  - `[medium]` `[patch]` Blind: Red→Amber Override with a "harder" reason — reason now follows the direction; hardening preferred.
  - `[low]` `[reject]` Blind: no guard on step-time spacing — a 10-minute gap against a handful of readings per step; adds a guard for an unseen case.
  - `[low]` `[reject]` Blind: replay does not check Override original or pack version — a changed target fails loudly; the rest is cosmetic.
  - `[low]` `[reject]` Blind: spec cost and code map disagree with code — fix is editing this build's spec.
  - `[low]` `[patch]` Blind: live week test checks nothing — spy asserts week 3 and the default.
  - `[medium]` `[patch]` VG: real-model record branch untested — same fix as the intent row.
  - `[low]` `[patch]` VG: live week not tested — same fix as the blind row.
  - `[medium]` `[patch]` VG: fixture currency test misses the snapshot — same fix as the blind row.
  - `[medium]` `[patch]` VG other: SQLite side files committed and rewritten by tests — same fix as the blind row.
  - `[medium]` `[patch]` Edge: replayed tool is_error ignored — same fix as the blind row.
  - `[low]` `[reject]` Edge: an unreadable reused record does not fall through — rare; deleting the record recovers, as the docs say.
  - `[low]` `[reject]` Edge: manifest without snapshot gives a traceback — only a hand-edited recording.
  - `[low]` `[reject]` Edge: --out naming a file gives a traceback — rare usage error.
  - `[low]` `[reject]` Edge: partly removed runs/ folder — rare OS-level failure.
  - `[medium]` `[patch]` Edge: failed move after delete loses the recording — swap with restore.
  - `[medium]` `[patch]` Edge: partial reset nests staging — the swap no longer deletes first.
  - `[low]` `[reject]` Edge: non-Copilot error in verify gives a traceback — paid calls stay in the cache; nothing is committed.
  - `[medium]` `[defer]` Edge: replay reports zero cost, so cap-dependent revisions diverge — deferred; the verify replay catches it.
  - `[low]` `[reject]` Edge: --live week beyond the data — run_weekly refuses it before any model call.
  - `[low]` `[reject]` Edge: week=0 through the API — the CLI enforces min 1.
  - `[low]` `[patch]` Edge: option combinations ignored — same fix as the blind row.
  - `[low]` `[reject]` Edge: corrupt SQLite crashes the scan — only a broken local database; fails loudly.
  - `[low]` `[patch]` Edge: leaks in file names — same fix as the blind row.
  - `[low]` `[reject]` Edge: chmod not restored if a banner write fails — out folder is throwaway.
  - `[low]` `[reject]` Edge: home-path false positive on a URL path — not seen in the synthetic data or recordings.
  - `[false]` `[reject]` Edge: fake recordings get only a shape scan — they hold no secret values; the real recording passes env secrets.

## Design Notes

Determinism: run IDs come from the clock and enter prompts, so record and replay must read the main clock the same number of times per step. Hook decisions read a separate clock; each step starts from its fixed time. A recording is accepted only after a replay of it passes, so any remaining drift is caught at record time, free.

Cost (worst case from caps): 2 Weekly Runs + 1 Follow-up + N edits, each capped at USD 5 (`run_budget.max_budget_usd`): USD 20 with one edit. Reused calls cost nothing.

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports` -- clean
- `uv run pytest`, `GITHUB_ACTIONS=true uv run pytest`, `uv run pytest -m slow --no-cov` -- pass, coverage gates hold
- `uv run copilot demo --recording tests/fixtures/demo_fake_recording --allow-fake-model --out out/demo` -- exit 0, labelled, < 3 min
- `uv run copilot demo` -- exit 1 with the record-first message

## Auto Run Result

Status: done

**Summary:** `copilot demo` replays UJ-1 offline from `runs/demo-recorded/` on a simulated clock: weeks 1-3 as a committed code-only snapshot, then week 4 (run, Override, finalise) and week 5 (run with pack, Follow-up, Override, two scripted edits, finalise). Model answers come from the replay LLMPort. Tool calls made inside a recorded call are replayed so their facts exist again. Every line, HTML page and the index is labelled. A miss stops with exit 1, naming the step, role and input key. `--record` records through the recording LLMPort; it reuses paid calls, verifies by replaying the new recording, leak-scans with the existing Redactor plus a home-path check, and swaps the recording in safely. `--live` runs one week for real. All three paths check that the key is present, state the cost and ask first. A fake-model recording lives under `tests/fixtures/` and replays only with `--allow-fake-model`. A CI `demo-replay` job runs with no secrets and `timeout 180`.

**Files:** `adapters/clock.py` (SimulatedClock); `adapters/llm_recording.py` (tool-call journal, is_error, reuse); `bootstrap/llm.py` (record and replay wiring, hook clock); `domain/demo.py` (manifest, steps, Override choice, leak rules); `bootstrap/demo*.py` (composition root, split into five modules); `cli/demo.py`, `cli/main.py`; `scripts/record_fake_demo.py`; `tests/fixtures/demo_fake_recording/`; `.github/workflows/ci.yml`; `.gitignore`; `docs/demo.md`; the README Demo section.

**Review:** 43 findings. Patched: 17 rows (12 fixes): 11 medium and 6 low. Deferred: 5 (in frontmatter). Rejected: 21 (17 low, 3 false and 1 rejected maybe-false), each with its reason in the triage log.

**Follow-up review recommended: true.** The real-model path cannot be checked offline: whether the SDK runs tool handlers inside the recorded call's context, and whether hook-free clock reads hold with real hooks. The verify replay at record time guards both, but only the owner's first `--record` will show it.

**Verification:** ruff format/check, mypy (593 files), lint-imports (12 kept): clean. `pytest`: 4986 passed, 99.36%; domain 99.8%. `GITHUB_ACTIONS=true pytest`: 4986 passed (history secret scan included). `pytest -m slow`: 2 passed. Fake replay through the CLI with the stdio source: exit 0, 9 steps in 5.9 s, 7/7 HTML pages bannered. `copilot demo` with nothing recorded: exit 1 with the record-first message.

**Residual risks:** no real recording yet; replayed pages show a code-only cost line; replay regenerates outputs with current code.
