# The offline demo (`copilot demo`)

The demo shows UJ-1 in under 3 minutes with no API key, no network and no cost (FR-67, AD-14): a Delivery Manager's weekly Run Reports, a Follow-up Run, the review with an Override, and the finalised SteerCo Pack. It runs the real commands on a simulated clock; only the model's answers come from a recording.

## What it runs

The recording starts from weeks 1 to 3, run code-only and finalised. Then:

1. Week 4: the Weekly Run with the three analysts (no pack), a RAG Status Override with a reason, finalisation.
2. Week 5: the Weekly Run with the analysts and the SteerCo Pack, a Follow-up question ("Which SKUs block most UAT scenarios?"), an Override, the scripted pack edits (the decision owner, the benefits timing) and any edit the owner added when recording, then finalisation.

Each step starts at a fixed simulated time, and the clock moves one second per reading, so a step gets the same run IDs whenever it runs. The Override's target and status are chosen once, when recording, from the run's Review Items (the first RAG Status that can be compared, moved one step), and kept in the manifest. Replay follows the manifest and never chooses again.

## Replay

```bash
uv run copilot demo
```

It reads `runs/demo-recorded/` and writes to `out/demo/` (`--out` to change it; a folder holding other files is refused, never deleted). Every line it prints starts with `[recorded]`, every HTML page gets a banner at the top saying it was replayed from a recording, and `out/demo/index.html` lists each step and where its outputs landed. It ends with how many steps it replayed and how long that took.

- Nothing recorded yet: it says so, points here and exits with 1. Nothing is written.
- A model call the recording does not hold (a prompt, schema or input changed since recording): it stops with exit code 1, naming the step, the agent role and the input key, and says to re-record. It never falls back to a model.

The final pages in `out/demo` carry the banner too, so their final folder's checksums no longer match: `out/demo` is something to look at, not a runs root to continue from.

## Record (once, by the owner)

```bash
uv run copilot demo --record
```

- Needs `ANTHROPIC_API_KEY` in the environment (checked, never printed). Without it, nothing is called.
- States the worst-case cost and asks before any call (`--yes` skips the question). Every line it prints starts with `[recording]`. Each capped call costs at most `run_budget.max_budget_usd` from `config/programs/PRG-ERP.toml` (USD 5): 2 Weekly Runs, 1 Follow-up and one per edit, so USD 25 with the two scripted edits, plus USD 5 per `--edit`.
- The expected cost is not measured yet. It is below the worst case: a call rarely uses its whole cap, and reused calls cost nothing. The first recording's actual cost shows in each run's Langfuse trace when the Langfuse keys are set, and in the Anthropic Console's usage page. The Run Report's "Run cost" line shows it only on the recording's own runs, under `runs/demo-recording-cache/work/`, which are removed once the recording is kept; a replayed page shows USD 0, because no call was made.
- Calls already recorded are reused and cost nothing: those in `runs/demo-recorded/` and those kept from a failed attempt in `runs/demo-recording-cache/` (git-ignored). A re-recording pays only for calls that changed.
- A call is reused whenever its input is unchanged. To have one answered (and paid for) again, delete its record, `runs/demo-recorded/calls/<role>/<input key>.json`, and the same file under `runs/demo-recording-cache/calls/` if it is there; to pay for every call again, delete both `calls/` folders.
- The hooks of the real model's calls read their own clock, so a recorded step reads the run's clock exactly as often as its replay.

The new recording is written to a staging folder. It replaces `runs/demo-recorded/` only when both checks pass:

1. a full replay of it runs without a miss;
2. no file in it holds a secret value, a credential shape, an email address, a phone number or a home-folder path (the `Redactor` of the traces, without the name pools: the names are the fictional pools themselves). Each leaking file is named with what it holds.

If week 5's pack is not ready after the edits, the recording stops with the readiness failures and their fixes. Re-run with one more `--edit "<request>"` per fix; the calls already paid for come from the cache:

```bash
uv run copilot demo --record --edit "Shorten the decisions title"
```

The recording holds `manifest.json` (every step as done, and `origin: real-model`), `calls/<role>/<input key>.json` (each answer and the product tool calls made inside the call, which replay runs again so the facts a query tool registered exist again) and `snapshot/` (the state after weeks 1 to 3). Commit `runs/demo-recorded/`.

## Options that do not go together

`--record` and `--live` exclude each other. `--edit` goes only with `--record`, `--week` only with `--live`, `--allow-fake-model` only with a replay; `--recording` does not go with `--live`, and `--out` does not go with `--record`. Such a combination is refused with exit code 1.

## Run one week live

```bash
uv run copilot demo --live --week 5
```

Builds weeks 1 to 4 code-only and final, then runs week 5 for real with its SteerCo Pack, under the normal spend cap and timeout (worst case USD 5). It needs the key and asks first, like `--record`. It writes to `out/demo-live/` (`--out` to change it), apart from replays, so a later `copilot demo` never wipes a paid live run. Every line it prints, the cost question included, starts with `[live]`.

## The fake-model recording (tests and CI)

`tests/fixtures/demo_fake_recording/` is the same demo recorded with canned answers instead of a model. Its manifest says `origin: fake-model`, so it replays only with `--allow-fake-model`, and its lines and pages say `FAKE MODEL`:

```bash
uv run copilot demo --recording tests/fixtures/demo_fake_recording --allow-fake-model --out out/demo
```

Regenerate it after a change to a prompt, a schema, a canned answer or the script (a test says when it is stale). Regenerating never reuses earlier calls: every canned answer is asked for again.

```bash
uv run python scripts/record_fake_demo.py
```

CI's `demo-replay` job replays the real recording within 180 seconds, with no secrets. Until one is committed it replays the fake-model recording and prints a warning saying so.
