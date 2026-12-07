# Traces a reviewer can open

Every Weekly Run is one Langfuse trace. This guide shows what a trace holds, how to see the verification gate catch a Claim and the analyst fix it, and how to check a trace, a doc or a screenshot before it is published (FR-66, Story 7.5).

## What a trace holds

A run's trace ID comes from its run ID, so one run is one trace. Each step is one observation under the run's root span:

- each analyst call is a generation (prompts, structured output, model, tokens and cost), named by its role, for example `risk_analyst`;
- each tool call is a tool, each hook decision a guardrail;
- the verification gate adds two spans per analyst and revision round:
  - `claim_revision`: the failing Claims sent back, each with its location, its text and the checks it failed with their details; its metadata names the attempt, the locations and the check names;
  - `claim_recheck`: what the re-check of the revised Claims found; its metadata lists the locations that `passed`, are `still_failing` or are `not_checked`, and its output gives the details of what still fails.

So the trace alone shows fail, revise and result: the analyst call, `claim_revision`, the revision call, `claim_recheck`.

Every event is redacted before it leaves the process: names from the fictional name pools, company names, email addresses, phone numbers and credentials become `[PERSON]`, `[COMPANY]`, `[EMAIL]`, `[PHONE]` and `[SECRET]`. Langfuse also gets the same redaction as its mask. Without the Langfuse keys the trace stays in memory.

## Keep a local copy

`copilot run --trace-export DIR` also writes the run's redacted trace to `DIR/<run_id>.trace.json` when the run ends: its run ID, its Langfuse trace ID (if the run was traced to Langfuse) and every event. It holds exactly what was sent to Langfuse. If the file cannot be written, a warning names the error type and the run goes on. `out/` is git-ignored, so `out/traces` is a good place for it.

`uv run python scripts/find_gate_revision.py DIR/<run_id>.trace.json` reads the export and prints, for each revision round, the events to open in order, each with its position in the trace (`#7`) and its span name. It exits with 0 if it found a round, 1 if the run had no gate revision, and 2 if the file is not a trace export.

## Try it offline

```bash
uv run python scripts/gate_revision_trace.py --out out/traces
uv run python scripts/check_publishable.py out/traces
```

The first command runs week 5 with fake analysts: no API key, no model call, no network. The Risk Analyst first cites a Work Item that does not exist, so it has no real source: `INT-999` (the uncited Claim of the story). The gate sends that Claim back with the failed `citations_exist` check, and the revision cites the real `INT-819` and passes. It writes the trace export and prints the sequence found in it. An excerpt (the `#` event numbers depend on the run):

```text
Gate revision 1 of 1: risk_analyst (risk), attempt 2: passed
  #1 agent_call risk_analyst: the call whose Claims failed
  #6 claim_revision: sent back raid_entries[0].description (failed: citations_exist)
  #7 agent_call risk_analyst: the revision call
  #9 claim_recheck: passed raid_entries[0].description
```

"Attempt 2" is the first revision: attempt 1 is the analyst's first answer, and each revision round adds one.

The second command checks the export before anything is shared: it should print no findings.

## Record the real trace (owner)

This makes real model calls. Its cost is bounded by the run's spend cap in `config/programs/PRG-ERP.toml` and shown in the Run Report's cost line; it is not measured here.

1. Put the Anthropic and Langfuse keys listed in `.env.example` into `.env` (git-ignored).
2. Run a week with the export on:

   ```bash
   uv run --env-file .env copilot run --program PRG-ERP --week 5 --trace-export out/traces
   ```

3. Find the gate revision in it:

   ```bash
   uv run python scripts/find_gate_revision.py out/traces/<run_id>.trace.json
   ```

   It prints the Langfuse trace ID and the spans to open. If it says "No gate revision in this trace.", the model got every Claim right this time: nothing was caught, so there is nothing to show. Run another week, or keep the fake-model sequence above as the example; never edit a trace to make one.
4. In Langfuse, open the trace by its ID and open the spans the finder named, in order.
5. To publish screenshots, save them as PNG files in `docs/media/traces/`. Before anything is made public, check the trace export itself, the screenshots, this guide and the README (where the link or images go):

   ```bash
   uv run python scripts/check_publishable.py out/traces/<run_id>.trace.json docs/media/traces docs/traces.md README.md --names out/names.txt
   ```

   `--names` is optional: a local file of other names to look for, one per line (`#` starts a comment), for example the people in your own Langfuse project. Keep it out of the repository; `out/` is git-ignored.
6. Look at every image yourself. The checker reads a PNG's text metadata, not its pixels: check each screenshot for names, email addresses, keys, your Langfuse organisation and project names, your account menu, other browser tabs and bookmarks. Crop what should not be shown.
7. A public Langfuse trace shows every span of the run, with all its prompts and outputs, not only the spans the finder names; the export you checked in step 5 holds the same events. Put the Langfuse link (only if you made the trace public in Langfuse) or the screenshots in the owner slot of the README's Traces section, replacing its placeholder line.

## What the checker finds

`scripts/check_publishable.py` takes files and folders. For each text file it checks every line; for a PNG it checks the text of its `tEXt`, `zTXt` and `iTXt` chunks, which screenshot tools fill with software names, authors and comments. It finds:

- credentials: Anthropic, Langfuse, Slack, GitHub and AWS key shapes, JSON Web Tokens, credential assignments, and the literal values of the credential variables set in the environment;
- email addresses and phone numbers;
- company and person names from the fictional pools, and the names of the local `--names` file;
- home folder paths, which name the user of the machine;
- private key blocks.

Each finding names the file, the line and the kind, and shows the line as redacted, never the value found. A file that is neither UTF-8 text nor a PNG (a JPEG, a PDF) cannot be checked and counts as a finding: convert screenshots to PNG. It exits with 0 when nothing is found, 1 otherwise, and always reminds you that the pixels of images still need your own look.
