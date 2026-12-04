# Calibrating the eval judge

Some qualities of the copilot's output cannot be checked by code: whether the cited text really supports a statement, whether a Risk is well described, whether the tone is right. A second AI model, made by another company (Mistral), scores those from 1 to 5. Before its scores mean anything, you score the same texts yourself, and code measures how far the two of you agree.

**Status: built, not yet run.** No example has been labelled and no judge has been called. The steps below are yours.

## What the owner does next

You need no coding knowledge. Copy each grey command into Terminal and press Enter.

| Step | What | Your time | Cost |
|---|---|---|---|
| 1 | Read and approve the rubrics | about 15 minutes | free |
| 2 | Make output to judge, then collect examples | about 15 minutes, mostly waiting | about $1.75 plus one Follow-up question (Claude) |
| 3 | Label the examples | 1 to 2 hours, in as many sittings as you like | free |
| 4 | Get a Mistral key | about 10 minutes | a prepaid top-up, see below |
| 5 | Calibrate | a few minutes | shown before it starts; at most about $1 |
| 6 | Let the judge score the copilot's output | a few minutes | shown before it starts; at most about $1 |
| 7 | Write the report | under a minute | free |

Times are estimates. The cost of step 2 is ten Weekly Runs at the one price measured so far ($0.1743); the Weekly Runs together stop at $20. The one Follow-up question comes after them and is not part of that cap: it has its own cap of $5 (`[run_budget]` in `config/programs/PRG-ERP.toml`).

**Before you start.** Open Terminal in the project folder: in Finder, right-click the folder, then Services, then New Terminal at Folder. Use the same Terminal window for all steps, or set the keys again in a new one.

### Step 1: approve the rubrics

A rubric says what each score from 1 to 5 means. There are four. Open them:

```bash
open -e evals/rubrics/claim_support.md evals/rubrics/risk_description.md evals/rubrics/run_report_tone.md evals/rubrics/steerco_pack_tone.md
```

Change any wording you do not agree with. When you are happy with one, change its line `Status: Draft for owner review` to exactly `Status: Approved by owner` and save.

Do this before labelling. If you change a rubric's wording later, the labels made with the old wording no longer count and you label those examples again. Changing only the status line is always safe.

### Step 2: collect examples

The examples are real texts the copilot wrote, so it has to run first. This calls Claude and needs your Anthropic key. Type the first line, press Enter, paste the key (nothing appears on screen, which is right) and press Enter again. Then run the other two.

```bash
read -s ANTHROPIC_API_KEY
```

```bash
export ANTHROPIC_API_KEY
```

```bash
uv run copilot eval --seed dev --weeks 1-10
```

It tells you the cost and asks before it starts: type `y`. When it has finished:

```bash
uv run copilot-judge collect
```

This picks up to 16 examples for each of three rubrics, up to 48 in all. "SteerCo Pack tone: 0 examples" is normal: eval runs draft no SteerCo Pack (only a normal `copilot run` does). If a rubric gets fewer than 15 examples, its scores will be shown without pass or fail.

### Step 3: label the examples

```bash
uv run copilot-judge label
```

You see one text at a time, with its rubric and its evidence. Type a number from 1 to 5. You can also type `s` to skip for now, `b` to go back and correct your previous answer, and `q` to stop. After the last example, press Enter to finish or type `b` to correct your last answer. Every answer is saved at once; run the same command again to continue.

Score what the rubric says, not what you think the judge would say. You will not see the judge's scores, and the judge has not scored anything yet. Use the whole scale: if every label is a 4, agreement cannot be measured.

### Step 4: get a Mistral key

1. Create an account at [console.mistral.ai](https://console.mistral.ai).
2. Add prepaid credit under billing. Mistral has no free API usage any more. Its pages do not name a smallest top-up; the two steps below need at most about $2.
3. At [admin.mistral.ai](https://admin.mistral.ai), under Privacy, switch off training on your data. All data in this project is synthetic, so this is good practice rather than a must.
4. Create an API key and copy it.

Then give it to this Terminal window. Type the first line, press Enter, paste the key, press Enter again, and run the second line. The key is not saved in any file.

```bash
read -s MISTRAL_API_KEY
```

```bash
export MISTRAL_API_KEY
```

### Step 5: calibrate

```bash
uv run copilot-judge calibrate
```

It shows the cost and asks before it sends anything: type `y`. The judge scores the examples you labelled, and you get one line per rubric with two numbers:

- **kappa**, the agreement between you and the judge: 1 is perfect, 0 is what guessing gives.
- how many **labelled examples** it rests on.

The judge's scores may pass or fail the copilot only where kappa is at least 0.6 and there are at least 15 labelled examples. Anywhere else, and as long as a rubric is still a draft, they are shown without pass or fail. With about 16 examples, one or two labels can move kappa across 0.6, so read it as a rough measure. If the copilot wrote few poor texts, kappa comes out low or cannot be measured. A low kappa is a result, not a mistake: it says this judge cannot be trusted on this question yet.

### Step 6: score the copilot's output

```bash
uv run copilot-judge score
```

The judge scores the output of the eval from step 2, up to 30 texts per rubric. Again it shows the cost and asks first.

### Step 7: write the report

```bash
uv run copilot eval-report
```

```bash
open -e evals/report.md
```

Look for "Judge calibration". Then tell Claude Code that the labels are ready to commit: they are in `evals/golden/judge/`.

## If something goes wrong

| You see | What to do |
|---|---|
| `Paused: the judge's API is busy` | Nothing is lost. Run the same command again in a few minutes. |
| `Mistral has no free API usage` | Add prepaid credit (step 4), then run the same command again. |
| `MISTRAL_API_KEY is not set in this terminal` | Do the last part of step 4 again in this window. |
| `got no valid score` | Add `--retry` to the command to ask the judge about those texts again. |
| `labels do not count` | The rubric's wording changed after you labelled. Run the label command again. |
| `The spend cap of one command is reached` | Run the same command again to continue. The cap is `max_usd` in `evals/eval_config.toml`. |
