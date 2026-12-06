---
title: 'Story 7.7: README first screen'
type: 'feature'
created: '2026-12-06'
status: 'done'
baseline_revision: '756e2034ce59f765b4b137dee6c626e24a45201b'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/_bmad-output/implementation-artifacts/epic-7-context.md'
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/docs/operating-model.md'
warnings: ['oversized']
deferred:
  - summary: >-
      The first screen may be taller than one laptop viewport (placeholder GIF plus a top-down diagram of seven nodes).
    evidence: |-
      Order is tested; rendered height on GitHub is not. Settle by the owner opening the README on GitHub after merge and, if the label sits too low, choosing a left-to-right layout or shorter node labels.
    location: >-
      README.md (Who decides what)
    severity: medium (unverified)
---

<intent-contract>

## Intent

**Problem:** The README opens with a one-line description and a 237-line command manual, so a hiring manager with three minutes (UJ-3, UJ-5) never sees what the project proves, who decides what, or that the data is synthetic (FR-63, FR-68).

**Approach:** Rewrite the top of `README.md` into a first screen holding, in order, the title, a GIF slot, a three-line "What this proves" block, a Mermaid autonomy diagram generated from the operating-model note's section 1 table, and a visible "Synthetic data, fictional company" label. Below it: where the project stands (honest about fakes), how it was built, links, install and checks, a Demo slot for Story 7.1, the existing Architecture section and an accurate folder structure. The long per-command sections move word for word to `docs/command-guide.md`. A test file checks order, links, the diagram against the table, and hygiene.

## Boundaries & Constraints

**Always:**
- First screen, in this order and nothing else between them except one short subtitle line under the title and blank lines: `# Agentic Delivery Copilot`; the GIF; `## What this proves` with exactly three bullet lines; the autonomy diagram (a `## Who decides what` heading, one ```` ```mermaid ```` block, one line linking to the full RACI in `docs/operating-model.md#1-who-decides-what`); a line containing `**Synthetic data, fictional company.**`; then the marker line `<!-- end of first screen -->`.
- GIF slot: `![Weekly Run → Run Report → SteerCo Pack](docs/media/demo.gif)` with a caption line `*Weekly Run → Run Report → SteerCo Pack.*` that stays true before and after the recording, and an HTML comment above it telling the owner: drop a GIF of at most 30 seconds and at most 10 MB, recorded from `copilot demo`, at exactly `docs/media/demo.gif`, replacing the placeholder; no README edit needed. Commit a placeholder `docs/media/demo.gif` generated once with Pillow (already installed via python-pptx): a single still frame, plain text only, reading "Demo recording coming soon" / "Weekly Run → Run Report → SteerCo Pack" / "Placeholder: no recording yet". No stock image, no screenshot, no invented recording. No generator script is committed (generated fixture).
- "What this proves" (FR-63; no digits, no quality numbers): (1) design an agentic workflow with clear human/agent boundaries (code runs the Weekly Run and computes every number, agents read and judge, the Delivery Manager decides and sends); (2) verify it with evals and guardrails (evals scored by code against a seeded answer key, a verification gate on every Claim; link `evals/report.md`; real-model eval results not in yet); (3) direct an AI coding agent to build it to a quality bar (Claude Code wrote the code under enforced guidelines and TDD).
- Autonomy diagram: one node per Signal Category, id `C<n>`, label exactly `"<n> · <Signal Category><br/>Autonomy: <Copilot autonomy><br/>Decides: <A><br/>Goes to: <Recipient><br/>Status: <Status>"`, each value copied verbatim from the operating-model section 1 table. Three subgraphs from the escalation policy bullets: `ALONE` ("Copilot acts alone: flags and warns", rows 1, 2, 7), `PROPOSES` ("Copilot proposes, the DM decides", rows 3–5), `PEOPLE` ("Only people: the copilot drafts, the DM sends", row 6). Nodes whose status is not `Built…` get a dashed `planned` class, as in the Architecture diagram. Must render on GitHub.
- `## How it was built`: the author specified the product, the architecture decisions and the evals; Claude Code wrote the code under enforced engineering guidelines (link `docs/engineering-guidelines.md`) and TDD; checks enforced by pre-commit and CI; link `docs/build-log.md` and `_bmad-output/planning-artifacts/`.
- `## Where it stands`: built and tested with fake models; the three Weekly Run analysts ran once on a real model on one synthetic week (week 5, per `docs/build-log.md` write-up 3); the verification gate's support verifier, Pack writer, Follow-up Run and eval judge have run only with fakes; no eval has called a real model, so no quality numbers are quoted (the eval report is code-only); not built: Slack and Tech Lead Signals (Epic 8), the offline demo replay (Story 7.1), frozen prompts and the held-out result (Story 7.2).
- `## Read more` links: operating model, ADRs (`docs/adr/README.md`), architecture diagrams, eval report, build log, command guide, demo (`#demo`).
- `## Install and run checks` keeps the current Checks content (uv, gitleaks, commands, `--no-cov` note, CI and `.env.example`), with a `### Checks` subheading kept (a test message points to README 'Checks'), plus a short list of the main commands, each linking to its section in `docs/command-guide.md`.
- `## Demo`: one or two sentences only: `copilot demo` (Story 7.1) will replay the journeys offline with no API key, and its instructions land in this section; until then the fake-model scripts in the command guide show each step. Do not write demo instructions.
- `## Architecture`: keep the current section unchanged except facts that are now wrong.
- `## Folder structure` (rename of Layout): every line accurate against the tree (e.g. `data/synthetic/` is empty, the committed data is under `src/mcp_delivery_data/data/42/`; `evals/golden/` is empty; answer keys are under `evals/answer_keys/`; `docs/` holds the operating model, ADRs, build log, command guide).
- `docs/command-guide.md`: sections "Synthetic Program data and the MCP server" through "Edit the SteerCo Pack in plain language" moved word for word, with a one-line intro, relative links fixed for `docs/`, and every she/her for the DM replaced by role or they/their.
- `docs/build-log.md`: add one Story 7.7 timeline row in the existing format; change nothing else.
- Tests in `tests/test_readme.py`, written first and seen failing. Plain English, GitHub-flavoured Markdown, roles not names, they/them.

**Never:**
- No quality number, eval score or cost figure in the first screen. No claim the repository cannot back up today.
- No real names (the owner appears not at all), no personal email, no absolute local paths, no real figures.
- Do not edit `docs/operating-model.md`, ADRs, code under `src/`, `sprint-status.yaml` or `wave-plan.md`.
- Do not write `copilot demo` instructions, and do not link a recorded video that does not exist.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Parts in order | `README.md` | title < GIF < What this proves (3 bullets) < mermaid diagram < label < end marker; install, folder structure and architecture headings after the marker | Test names the missing or misplaced part |
| Diagram drift | ops-model table cell edited | diagram test fails naming category and field | — |
| Grouping drift | escalation policy rows changed | test fails naming the node and subgraph | — |
| Broken link | relative link or `#anchor` in README or command guide | test lists each unresolved target (files exist; anchors match GitHub heading slugs in the target Markdown file) | external `http(s)` and `mailto` links skipped |
| GIF slot | `docs/media/demo.gif` | file exists, starts with `GIF87a`/`GIF89a`, ≤ 10 MB | — |
| Honest proof | "What this proves" bullets | no digit, no `%` | — |
| Hygiene | README and command guide | no `/Users/`, no email address, no she/her/hers/he/him/his | — |

</intent-contract>

## Code Map

- `README.md` -- rewrite top; keep Checks (lines 7-21) and Architecture (167-224) content; move lines 23-165 to the guide; fix Layout (226-237) and Status line (5).
- `README.md:70`, `README.md:103` -- "her role", "she logs it" for the DM: replace with role / they when moving.
- `README.md:117` -- link `docs/judge-calibration-guide.md` becomes `judge-calibration-guide.md` in the guide; same for `docs/steerco-visual-standard.md`, `docs/run-report-sections.md` (plain-text mention).
- `docs/operating-model.md:12-24` -- section 1 table and Channel line (source, read-only); `:26-32` escalation policy bullets ("**Alone:** rows 1, 2 and 7", "**Proposes, the DM decides:** rows 3 to 5", "**Only people:** anything reaching the client (row 6)"). Heading slug `1-who-decides-what`.
- `docs/build-log.md:120-122` -- write-up 3: the only real-model run (week 5, three analysts). Timeline table rows at lines 5-24.
- `evals/report.md` -- code-only dev eval; held-out "not run yet". Do not quote its numbers.
- `docs/adr/README.md`, `docs/architecture/diagrams.md` -- link targets.
- `tests/test_secret_scan.py:48` -- message "see README 'Checks'": keep a `Checks` heading.
- `tests/test_env_example.py` -- example of a top-level repository test (style, `Path(__file__).parents`).
- `.pre-commit-config.yaml` -- hooks run on commit (ruff, mypy, lint-imports, gitleaks); never bypass.
- Pillow 13 is in the venv (`uv run python`), via python-pptx.

## Tasks & Acceptance

**Execution:**
- `tests/test_readme.py` -- write tests for every matrix row, plus the "How it was built" statement and the first-screen links (operating model, eval report, `#demo`); run and see them fail -- TDD for a docs story.
- `docs/media/demo.gif` -- generate the placeholder once with Pillow from a scratch script outside the repo -- one-file-drop slot.
- `docs/command-guide.md` -- create from the moved sections -- keeps every fact out of the hiring manager's way.
- `README.md` -- rewrite per Boundaries -- the story.
- `docs/build-log.md` -- add the Story 7.7 row -- docs move with code.

**Acceptance Criteria:**
- Given the README on GitHub, when a reader opens it, then the first screen shows title, GIF slot, three-line proof, the rendered autonomy diagram and the synthetic-data label in that order, and installation, folder structure and code come after it.
- Given the README, when a reader looks for how it was built, then it states the author specified the product, architecture decisions and evals and Claude Code wrote the code under enforced guidelines and TDD.
- Given the owner drops a GIF at `docs/media/demo.gif`, when the README renders, then it shows the recording with no other edit.
- Given all checks, when run, then ruff, mypy, lint-imports and pytest (with coverage) pass and a `git grep` for the owner's home folder path at HEAD is empty.

## Spec Change Log

## Review Triage Log

### 2026-12-06 — Review pass
- verdicts: 32 findings — high 1, medium 5, low 15, false 9, maybe-false 2
- findings:
  - (verification-gap) none filed.
  - `[low]` `[patch]` Intent: GIF path only in hidden HTML — added "The recording goes at docs/media/demo.gif" to the placeholder image; it disappears when the real GIF replaces it.
  - `[medium]` `[patch]` Intent: Demo stub mid-README, not near the end — moved `## Demo` to be the last section; new test `test_demo_section_comes_last`.
  - `[low]` `[patch]` Intent: "ran once" hides two failed real runs — now "completed one run".
  - `[maybe-false]` `[defer]` Intent: first screen may not fit one viewport (GIF + TB diagram) — order is what FR-63 fixes; rendered height can only be judged on GitHub by the owner.
  - `[false]` `[reject]` Intent: diagram drift test skips R, C, I — the diagram deliberately shows autonomy, decider, recipient, status; the line under it now says so and links the full RACI.
  - `[false]` `[reject]` Intent: GitHub render not proven — rendered with Mermaid 11 at implementation; GitHub uses the same engine.
  - `[false]` `[reject]` Intent: fakes statement below the marker — the first screen's proof bullet says real-model eval results are not in yet; detail follows directly below.
  - `[false]` `[reject]` Intent: command guide and pronoun rewrite not asked — keeps facts accurate (H2) and follows the they/them rule for the DM.
  - `[false]` `[reject]` Intent: three bullets wrap to more lines — three items is the reading the PRD's block uses.
  - `[high]` `[patch]` Edge: spec holds the literal home path, so `git grep` hygiene check fails on commit — reworded both lines.
  - `[low]` `[patch]` Edge: "rows N to M and K" drops rows inside the span — `_row_numbers` expands every span.
  - `[low]` `[patch]` Edge: a RACI row in no policy bullet passes — test asserts the bullets cover every row once.
  - `[low]` `[reject]` Edge: overwritten duplicate bullets — covered by the new once-only assertion.
  - `[low]` `[reject]` Edge: `:::planned` or `style` dashing not parsed — not used; adds parser complexity.
  - `[low]` `[reject]` Edge: non-C nodes unchecked — not used; parser complexity for an unlikely edit.
  - `[low]` `[reject]` Edge: second table or escaped pipe in section 1 — not present; the zip would fail loudly.
  - `[low]` `[reject]` Edge: unclosed comment or fence raises IndexError — fails loudly, which is acceptable.
  - `[low]` `[reject]` Edge: `~~~`, reference links, `<...>` targets — none used in either doc.
  - `[low]` `[reject]` Edge: emphasis in headings changes slugs — no heading uses emphasis.
  - `[medium]` `[patch]` Blind: subtitle implied the copilot sends after approval — now "for the Delivery Manager, who decides and sends. The copilot sends nothing."; staffing added.
  - `[medium]` `[patch]` Blind: "Phase 1 is built" contradicts the not-built list; Epics 9, 10 missing — "Most of Phase 1", Phase 1 gaps (7.1, 7.2, 7.5) split from Phase 2 (Epics 8–10).
  - `[maybe-false]` `[defer]` Blind: first screen height — same as the intent row above.
  - `[false]` `[reject]` Blind: placeholder in the top slot; alt text describes absent flow — the task requires a marked placeholder; the image says so, and the alt stays true once the GIF lands.
  - `[low]` `[patch]` Blind: config paragraph under the edit heading — own heading `## Program configs and common options`.
  - `[medium]` `[patch]` Blind: evals had no heading — `## Run and report the evals` in the guide; README bullet links it; heading test extended.
  - `[low]` `[patch]` Blind: guide intro claims every script; `justify-number` missing from main commands — intro narrowed; `justify-number` added.
  - `[low]` `[reject]` Blind: guide has no table of contents — GitHub shows an outline; not needed.
  - `[low]` `[patch]` Blind: diagram is a subset without saying so — line under it names what each box shows and links RACI, channels and policy.
  - `[low]` `[patch]` Blind: owner note above GIF untested — test asserts path, 30 seconds, 10 MB.
  - `[false]` `[reject]` Blind: moved section bodies untested — verified word for word by diff at review; a body test would freeze prose.
  - `[false]` `[reject]` Blind: row parser fragile — same as the edge row, patched there.
  - `[medium]` `[patch]` Blind: label "every figure" too broad; CLI edge missing `justify-number` — label now "project figure"; CLI edge lists `justify-number`.
  - (reviewer-owner) `[low]` `[patch]` Stale moved sentences said readiness checks and speaker notes were still to come (Story 5.7 is done) — reworded to point at Finalise the SteerCo Pack.

## Design Notes

The marker comment makes "first screen" testable without guessing pixel heights. The diagram is a hand-written Mermaid block checked by the test, not generated, so the README stays plain Markdown; the test is what keeps it from drifting. A committed placeholder GIF (rather than a missing image) keeps the README free of a broken-image icon and keeps the drop to one file. Mermaid labels: quoted strings, `<br/>` line breaks; avoid `#`, backticks and unescaped double quotes inside labels.

## Verification

**Commands:**
- `uv run ruff format --check .` -- expected: no changes
- `uv run ruff check .` -- expected: clean
- `uv run mypy` -- expected: no errors
- `uv run lint-imports` -- expected: contracts kept
- `uv run pytest` -- expected: all pass, coverage thresholds hold
- `GITHUB_ACTIONS=true uv run pytest` -- expected: all pass
- `uv run pytest -m slow --no-cov` -- expected: all pass
- `git grep` for the owner's home folder path at HEAD -- expected: empty

**Manual checks (if no CLI):**
- Render the README's Mermaid blocks with Mermaid 11 in a browser: no syntax error, labels readable.

## Auto Run Result

**Summary.** The README now opens with the title and subtitle, the demo GIF slot (a committed placeholder at `docs/media/demo.gif` that names its own path), a three-line "What this proves" with no numbers, the "Who decides what" Mermaid diagram checked cell by cell against the operating-model RACI table and escalation policy, and the "Synthetic data, fictional company" label. Below: where it stands (one real-model run of the three analysts on week 5; everything else fakes only; no quality numbers), how it was built, links, install and checks, the main commands, Architecture, Folder structure and a final Demo slot for Story 7.1. The per-command sections moved to `docs/command-guide.md`.

**Files.**
- `README.md`: new first screen and sections; accurate folder structure; `justify-number` on the CLI edge.
- `docs/command-guide.md`: moved command sections, links fixed, DM as they; eval and config headings; two stale Story 5.7 sentences updated.
- `docs/media/demo.gif`: text-only placeholder.
- `docs/build-log.md`: Story 7.7 row.
- `tests/test_readme.py`: 17 tests (order, proof, links and anchors, diagram vs table and policy, GIF slot and owner note, hygiene, moved sections, Demo last).

**Review.** 4 layers, 32 findings: 15 patches applied (1 high, 4 medium, 10 low counted by row), 1 item deferred (first-screen height), the rest rejected with reasons in the triage log. Follow-up review: false; the high (home path in this spec) is fixed and checked by `git grep`.

**Verification.** ruff format and check, mypy, lint-imports pass; `pytest` 4870 passed, coverage 99.44%; `pytest -m slow --no-cov` 2 passed. `GITHUB_ACTIONS=true pytest`: 4869 passed, 1 failed: `test_repository_history_scans_clean` flags generic-api-key in `tests/fixtures/demo_fake_recording/` from commit a66da562 on the Story 7.1 branch, which the scan reads because branches share one repository; that commit is not in this branch, and gitleaks on this branch's history and new files finds no leaks. The diagram rendered with Mermaid 11.

**Residual risks.** Rendered height of the first screen on GitHub (deferred). Story 7.1 must fill the existing `## Demo` section rather than add a second one.
