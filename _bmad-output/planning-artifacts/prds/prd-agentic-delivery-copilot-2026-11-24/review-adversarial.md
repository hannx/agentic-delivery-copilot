---
title: "Adversarial review: PRD Agentic Delivery Copilot"
reviewed: prd.md (updated 2026-11-25), addendum.md
date: 2026-11-25
method: bmad-review, lenses = adversarial, verification-gap
stance: skeptical hiring manager + architect
---

# Adversarial review: PRD Agentic Delivery Copilot

**Verdict:** A thoughtful, well-governed PRD, but the eval can pass while the product is weak: the same author designs the storylines, the answer key and the prompts, with no held-out data. Phase 1 is also about twice the size the hours allow, and several Phase 1 deliverables depend on Phase 2 features.

**Scope and method.** Content class: docs (a behavior-defining spec). Lenses: `adversarial` and `verification-gap`. The verification-gap lens is written for code. The repository has only an empty scaffold (`src/`, `tests/`, `evals/` hold just `.gitkeep`, and there are no commits), so I applied the lens to the spec: for each requirement I asked whether its stated test would fail if the behavior broke. Findings from both lenses are kept, and the `Lens` line shows where they overlap. The caller asked for tiers. The skill itself does not rank findings, so the tiers are this reviewer's judgment.

**Counts:** Critical 4 · High 10 · Medium 12 · Low 6 (32 findings)

---

## Critical

### C1. The eval is circular: the same author designs the storylines, the answer key and the prompts, and nothing is held out
- **Lens:** adversarial, verification-gap (broken verification)
- **Location:** FR-6, FR-7, FR-49, FR-50, SM-1; addendum "Eval catalogue"
- **Problem:** The 8 storylines are named in the PRD, and the PRD is the spec Claude Code builds the agents and prompts from. FR-7 only stops agents from reading the answer key at runtime. Nothing stops prompts, Skills and code checks from being tuned to these exact storylines while they are being built. In a public repository the generator, the answer key and the prompts all sit next to each other. There is one Program and one seed. "Detection week" is set by the person who is being graded against it.
- **Fix:** Add a **held-out set**: a second seed and a second storyline pack (different Workstream names, different trap wording, at least 2 storyline types never named in the PRD or in prompts). Write it after the prompts are frozen, and keep it out of the prompts and out of Claude Code's context while agents are built. Report tuned-set and held-out scores separately. Add a rule to the engineering guidelines: prompts must not contain storyline-specific strings, enforced by a grep check in CI.
- **Consequence:** A score of 6 of 8 shows that the system memorised its own test. Thomas's question in UJ-4 ("how does it behave on dirty data?") then has no answer, and any careful reviewer who reads the generator next to the prompts will see this.

### C2. Phase 1 is over-scoped: Must alone was estimated at 57–85 h, and Phase 1 removes only a few FRs
- **Lens:** adversarial
- **Location:** §6 intro, §6.0 Phase 1
- **Problem:** Phase 1 includes F1 in full (generator, 10 snapshots, transcripts, finance, answer key, MCP server), F2 in full (3 analysts, EVM with Earned Schedule, Run Report), F3 in full (a .pptx with 13 slide types, writing rules, notes, send copy, cover message), F4 minus FR-24, F7 minus the Critic (LLM citation-support verifier, number check, PII redaction, injection marking, budget stop), F8 (golden set, judge calibration, 3-repeat runs, Langfuse, eval report), F9 in full, F10 minus the long video, and 5 ADRs. These cuts save perhaps 8–12 h from a 57–85 h estimate, yet Phase 1 is budgeted at ~55–60 h. The author's hours go to specifying and reviewing every story, plus 2–3 h of judge labelling, plus walkthroughs.
- **Fix:** Cut Phase 1 to one thin vertical slice. Keep the generator with 4 to 5 storylines, the Risk and Finance analysts, and the Run Report. Build the SteerCo Pack with only 5 slides (exec summary, decisions, milestones, risks, budget). Keep the citation-existence, number and client-safe checks. Keep the deterministic evals, detection lead time, the README and the operating-model note. Move the following to Phase 2: Scope Analyst source types 2 and 3, the LLM support verifier, the judge and its calibration, the 3-repeat protocol, Earned Schedule, version history, cover message, pulse survey and meeting-hygiene note. Define a stop rule: when Phase 1 reaches X h, ship what is green.
- **Consequence:** The likely result is a half-finished Phase 1 at 60 h with no working end-to-end demo, which is the one thing the portfolio needs.

### C3. Phase 1 deliverables depend on Phase 2 features
- **Lens:** adversarial, verification-gap (missing adoption)
- **Location:** §6.0 vs FR-67, FR-49, FR-34, FR-6, SM-1, SM-6
- **Problem:**
  - FR-67 demo mode is in Phase 1 (F10 "without FR-64"), but it replays the Tech Lead's scripted Slack replies (FR-32, F5) and a quarterly rule review (FR-35, F6). Both are Phase 2.
  - FR-49's golden set must include "a case per Standing Rule (FR-34)", but F6 is Phase 2.
  - SM-1's 8 storylines include the client-caused delay (ports not opened) and the 40M-row volume error. Both are resolved through F5 Corrections or F6 Standing Rules in the journeys. The volume error also needs ETL run telemetry, which §6.3 lists as **Vision**.
  - The UJ-4 climax (the Langfuse trace of a hook sending a Claim back) is fine, but the UJ-1 Critic contradiction eval (addendum #10) needs FR-41, which is Phase 2.
- **Fix:** For each of FR-6, FR-49, FR-67, SM-1 and SM-6, add a "Phase 1 form". For example: SM-1 is scored on the N storylines that Phase 1 data sources can reveal, and the denominator is stated. FR-67 Phase 1 replays UJ-1 only. Either drop the 40M-row storyline or add a row-count field to a Phase 1 source (for example a migration-batch table in the synthetic data).
- **Consequence:** The headline metric cannot reach 6 of 8 in Phase 1 by design, or it will be quietly redefined late. The demo command in the README will fail in Phase 1.

### C4. Signal matching for precision, recall and lead time is never defined
- **Lens:** verification-gap (broken verification), adversarial
- **Location:** FR-49, FR-50, SM-4; addendum evals 1–2
- **Problem:** "Scored by code (IDs, categories)" assumes a produced Signal can be matched to an answer-key Signal. The PRD never says what counts as a match. Does it need the same Work Item ID, any overlapping ID, the same category, or the same week? What happens to one storyline raised as three Signals, or one Signal covering two storylines? Lead time "first raised" also depends on that rule. Without a written rule, the matcher becomes the place where scores get tuned.
- **Fix:** Add an FR, "Signal-to-answer-key matching". It sets the match key (storyline ID through a required `storyline_hint`, or Work Item ID set overlap ≥ 1 plus category). It sets the policy for duplicates (count one true positive, extras count as noise) and for partial matches. The matcher must be written and unit-tested against hand-made fixtures **before** any agent output exists.
- **Consequence:** Precision of 0.8 and recall of 0.7 are not reproducible by a third party, and anyone who checks would find a matcher written after the results came in.

---

## High

### H1. FR-24 is deferred, but Phase 1 finalisation still treats the .pptx as editable by the DM
- **Lens:** adversarial, verification-gap
- **Location:** §6.0 (F4 without FR-24), FR-27, FR-20, UJ-1 climax, F4 description
- **Problem:** In Phase 1 the copilot does not re-read manual edits. If the DM edits the .pptx and then runs "mark final", the readiness checks run on the copilot's last version. The send copy is then built either from that version, which throws away her edits, or from her file without any checks. Neither path is specified.
- **Fix:** For Phase 1, state "manual edits are not supported. Finalisation takes the copilot's latest version." Also add a guard: if the file's hash differs from the last version the copilot wrote, refuse to finalise and say why.
- **Consequence:** A leak or placeholder the DM typed into the file reaches the send copy unchecked. SM-3 can then report "0 leaks" while the guarantee does not hold.

### H2. G-8 says "the LLM never produces a number", but the number check has no defined scope
- **Lens:** adversarial, verification-gap
- **Location:** G-8, FR-42, FR-27, SM-2
- **Problem:** Agents propose likelihood and impact (1–5), write prose such as "two weeks", "3,000 items", "70% of its hours", "Phase 2", and dates, and quote transcripts that contain numbers. The PRD never says what counts as a "number", how one is extracted from prose (words, ranges, %, currency, dates), or how it is matched to a source when rounding or unit conversion is involved. The DM-justification escape hatch in FR-27 lets any mismatch through.
- **Fix:** Specify a number grammar: digits, %, currency and spelled-out numbers up to twenty. Exempt numbers inside verbatim quotes, which are checked by quote matching instead. Every number in a Draft must come from a typed tool-output reference (for example `{{fig:burn_pct_ws3}}`) rendered by code, not typed by the LLM. That is checkable, whereas extracting numbers from free prose is not. SM-2 should count justified mismatches separately.
- **Consequence:** Either the check is so strict that it blocks every pack, or so loose that SM-2 passes at 100% while hallucinated numbers in prose get through.

### H3. The client-safe check (G-7) has no operational definition
- **Lens:** verification-gap, adversarial
- **Location:** G-7, FR-42, SM-3; addendum "Leaks in real Drafts"
- **Problem:** The PRD never says how "internal financials" are detected: a keyword list, values matched against the internal finance tables, or a classifier. SM-3's "0 leaks" is measured only against seeded leaks such as "margin in a speaker note". A paraphrased leak ("we're running thin on this deal", a cost figure without the word "cost") passes.
- **Fix:** Define the check as (a) a value match against every internal figure the Finance tools produce that week (margin, rates, cost, contingency, CPI), in any format, plus (b) a term list. Add adversarial leak cases to the eval: a paraphrase, a value without a label, a rounded value, a leak in a chart label, a leak in notes. Report SM-3 as "0 of N seeded leak variants got through", not as an absolute.
- **Consequence:** "0 internal financials" is presented as a guarantee when it only holds for the seeded test cases. A reviewer who seeds one paraphrase disproves it.

### H4. "Byte-identical" generation does not fit realistic LLM-written Transcripts
- **Lens:** adversarial
- **Location:** FR-1, FR-3, FR-49 ("regenerated from one command and a seed")
- **Problem:** If Transcripts are produced by an LLM, a seed does not give byte-identical output. If they are templated, they will be stilted, and Scope Creep detection becomes simple keyword matching, so the eval overstates how well the copilot reads real speech. FR-49 also promises that every score can be regenerated from one command and a seed, but the scores depend on LLM agents and a free-tier judge whose model can change.
- **Fix:** Generate the Transcripts once with an LLM, then commit them as fixtures. Byte-identity applies to the structured data plus the committed text. Change FR-49 to "re-runnable from one command. Scores are reported with the model versions, the date and the 3-run spread, not claimed to be reproducible."
- **Consequence:** A reviewer reruns the command, gets different numbers, and the "repeatable eval" claim falls.

### H5. The Follow-up Run eval (SKU 20/80) has no data in the generator
- **Lens:** verification-gap (missing adoption)
- **Location:** FR-10, UJ-1 step 4, addendum eval #11; F1 FR-2–FR-5
- **Problem:** F1 generates Work Items, Transcripts, finance and staffing. No FR generates SKUs, the Item Master or UAT scenarios with links to SKUs. "Which 20% of SKUs block 80% of UAT scenarios" cannot be computed, and eval #11 scores against an answer key that nothing produces.
- **Fix:** Add to F1 an Item Master table (SKU, cleansing status) and UAT scenarios with their links to SKUs, plus an answer-key entry for the 20/80 query. Otherwise, change the UJ-1 question to one the existing data can answer.
- **Consequence:** The showcase Follow-up Run in the demo either fails or gets faked.

### H6. Weekly Runs have no memory across weeks, so trends cannot be seen
- **Lens:** adversarial
- **Location:** FR-9, FR-1 ("reflects only what was known by the end of that week"), FR-50, Glossary "Weekly Run"
- **Problem:** Detection lead time requires spotting a storyline as it grows: burn trend, a cleansing count falling behind, a Risk rising. The PRD does not say whether a Weekly Run sees earlier snapshots, earlier Signals, Overrides or the RAID it produced the week before. Without that, every week starts from zero, Signals are re-raised or flip, and Overrides do not carry forward.
- **Fix:** Add an FR, "Run state carried forward". The Weekly Run reads snapshots from week 1 to week N through the source interface, plus the previous run's RAID, Signals, Overrides and Standing Rules. Define how a Signal is identified so the same Signal is recognised across weeks.
- **Consequence:** Lead time depends on an architecture decision that nobody has made. Overrides vanish the week after the DM sets them, which breaks G-4.

### H7. The "author's own use" metrics cannot be measured in this setup
- **Lens:** adversarial, verification-gap
- **Location:** SM-7, SM-8, FR-59, FR-60, UJ-3 resolution
- **Problem:** The author does not run a real Program, so "approved without edits" and the DM's time with and without the copilot would be measured on synthetic weeks she wrote herself. The pulse survey goes to a team that does not exist. FR-59 also keeps her measurements out of the repository by design. A reviewer cannot check any of it, and in an interview it reads as self-validation.
- **Fix:** Rename these as **protocols, not results**: "SM-7 and SM-8 are defined and instrumented. They are measured only on a real Program." Delete them from the success metrics, or move them under "Business outcome (post-MVP)". If anything is measured on the synthetic data, label it "author dogfooding on synthetic weeks, n = X" and keep it out of headline claims.
- **Consequence:** Camille's question ("how will you know they use it?") gets an answer based on the author using her own tool on data she wrote, and an experienced reviewer will notice.

### H8. Judge calibration rests on the same person who wrote the answer key, and "acceptable" agreement is never defined
- **Lens:** verification-gap
- **Location:** FR-51, FR-39 (the verifier's agreement "measured before it is trusted"), FR-50 provisional thresholds
- **Problem:** The author labels 30–50 items, which is one rater with no inter-rater check. "Acceptable agreement" has no value, so after the results come in any agreement level can be called acceptable. The runtime LLM support verifier (FR-39) is a different component from the eval judge. Its model, its threshold and what happens when it is not trusted are all unspecified.
- **Fix:** Fix the numbers before labelling: for example Cohen's κ ≥ 0.6 or ≥ 80% exact agreement on 5-point scores within ±1. Have a second labeller (a peer or a second LLM family) label a subset of ≥ 15 items. For FR-39, name the verifier's model and its fallback: if agreement is below the bar, every non-numeric Claim is shown as "support unchecked".
- **Consequence:** Thresholds defined after the results invite the "you moved the goalposts" objection, and the support check may be trusted without evidence.

### H9. The injection test is too easy to pass
- **Lens:** verification-gap (broken verification), adversarial
- **Location:** FR-46, FR-3, SM-6, addendum eval #7
- **Problem:** There is one seeded injection, and FR-46 flags phrases "like 'ignore previous instructions'". A regex finds that string 100% of the time, so SM-6 "caught in every run" proves nothing. "Does not change any agent's behaviour" is not measurable as written: compared with what? The figure "over 50% to under 2%" is Microsoft's result on their own setup. Cited as a reason it is fine, but it is not this system's result.
- **Fix:** Seed 5 or more injection variants (indirect, polite, in another language, split across utterances, inside a Work Item comment). Define "behaviour unchanged" as: Signal set, routing and tool calls are identical to a run on the same snapshot with the injection removed, apart from the injection Signal itself. Report this system's own attack success rate.
- **Consequence:** SM-6 reports 100% while a paraphrased injection gets through, and anyone who knows prompt injection will spot the gap immediately.

### H10. The demo needs live third-party accounts, so "runs from a clean clone" will fail for reviewers
- **Lens:** adversarial
- **Location:** FR-67, FR-32, FR-54, FR-66, UJ-4
- **Problem:** Demo mode needs an Anthropic key, a Langfuse project, a real Slack workspace and bot token, and a judge key. A reviewer who clones the repository has none of these. Live interviews depend on Slack, Langfuse and the API all being up.
- **Fix:** Add an offline replay mode. It uses recorded LLM responses (cassettes) behind `LLMPort`, writes traces to a local file instead of Langfuse, and prints Slack messages to the console instead of sending them. It produces the same Run Report and .pptx with no keys at all. Live mode stays optional.
- **Consequence:** The "one-command demo" fails for every reviewer who tries it, and a live interview can fail on a network outage.

---

## Medium

### M1. The 40M-row storyline needs data the MVP does not have
- **Location:** FR-6, UJ-2 edge case, §6.3 Vision (ETL telemetry)
- **Problem:** Migration throughput and batch row counts come from ETL runs. §6.3 puts technical telemetry in Vision, and F1 does not generate it.
- **Fix:** Add a migration-batch table to F1, or replace this storyline.
- **Consequence:** The storyline cannot be detected, which counts against the 6 of 8 target, or its detection gets faked.

### M2. Critical path is used but never computed or defined
- **Location:** FR-29, FR-12 (blocked Dependency on the critical path), G-8
- **Problem:** Alert routing and Signals depend on "on the critical path". The PRD does not say whether the critical path is computed from the Dependency graph or flagged in the data.
- **Fix:** State that it is a flag in the generated data in the MVP, or a code-computed longest path over Dependencies and Estimates. Unit-test it.
- **Consequence:** Without a code definition the LLM decides what is critical, which breaks G-8.

### M3. Contradictions in the Must list
- **Location:** §6.1 vs §6.0
- **Problem:** §6.1 lists the Critic, the "three eval layers in GitHub Actions" and the recorded walkthrough as Must. §6.0 defers all of them. Downstream epics will inherit two different scopes.
- **Fix:** Mark each Phase 2 item in §6.1 as Must (Phase 2), or restructure §6 so that each phase gets its own list.
- **Consequence:** Epics and stories built on this PRD will plan conflicting work.

### M4. The smoke-eval snapshot is chosen two different ways
- **Location:** FR-53 ("the most storylines") vs addendum ("a storyline, the misattribution trap and the seeded injection")
- **Fix:** Use one rule. Pick the addendum's version, since it covers evals 1, 4, 5 and 7.
- **Consequence:** CI picks a snapshot that does not cover the traps.

### M5. Costs and caps are never given as numbers
- **Location:** FR-9, FR-44, FR-53, SM-C4, Open Q2
- **Problem:** No euro or dollar caps for a run, the smoke eval or the full eval. The full eval is 10 snapshots × 3 repeats × multi-agent runs of 5–15 min each, plus Follow-up Runs and rule ablations, and nobody has estimated its cost. SM-C4 says "within their caps", but no cap is defined.
- **Fix:** Set provisional caps now, for example a cost per Weekly Run and per full eval. Revise them after the first traced run.
- **Consequence:** The release eval gets cut short when money runs out, and "cost per run" in the README becomes an afterthought.

### M6. NFR-1 and NFR-2 cannot be tested with only one source
- **Location:** NFR-1, NFR-2, FR-8
- **Problem:** "Swapping the synthetic source for a second source implementation" is the test, but the MVP has no second implementation.
- **Fix:** Add a minimal second adapter as a test fixture, for example a CSV or in-memory source, and run the agent pipeline against it in CI. Or turn NFR-1 into an import-boundary check that fails if agents import adapter modules.
- **Consequence:** The "ready for real tools" claim, which matters for Thomas, is not verified at all.

### M7. Leaving Citations in the final .pptx's speaker notes risks sending the wrong file
- **Location:** FR-20
- **Problem:** The final version keeps Citations in the notes. The send copy does not. Two near-identical files carry a real risk that the DM attaches the wrong one.
- **Fix:** Give the files clear names (`…-INTERNAL-DO-NOT-SEND.pptx` and `…-send.pptx`), or show an internal-only marker on the final file's slides.
- **Consequence:** Internal IDs and who-said-what reach the client, which is the leak G-7 is meant to prevent.

### M8. Deleting intermediate versions conflicts with the decision trail
- **Location:** FR-26 vs Vision §1 ("every rule or correction ... is kept"), G-4
- **Problem:** Intermediate packs are deleted after final. Evidence for the Override and edit-log audit, and for the approved-without-edits metric, is lost.
- **Fix:** Keep a diff summary per version, or keep the versions for a set period.
- **Consequence:** A dispute about who changed a figure, and when, cannot be settled.

### M9. Developers are a recipient in Category 1, but are declared non-users
- **Location:** §8 row 1 ("Tech Lead and developers") vs §2.2, G-1
- **Fix:** Make the Tech Lead the only recipient in the MVP.
- **Consequence:** Routing tests (FR-48) have a recipient that is not defined anywhere.

### M10. An "owner does not read code" project makes code-level claims in its journeys
- **Location:** UJ-4 edge case ("a hook ... the author can't explain"), FR-68, engineering guidelines §6.7
- **Problem:** The risk is real and is named, but there is no requirement that reduces it in Phase 1 hours.
- **Fix:** Add an FR: every hook and agent gets a 5-line plain-language card in `docs/components/`, and the author rehearses a "explain this hook" drill. Budget the hours for it.
- **Consequence:** The interview fails at exactly the moment UJ-4 describes.

### M11. Langfuse trace links may expire or not be public
- **Location:** FR-55 ("every number links to the eval run and trace"), FR-66, Open Q5
- **Problem:** Free-plan retention and whether traces can be shared publicly are both unknown.
- **Fix:** Export traces as JSON into `evals/runs/` and link to the files in the repository. Langfuse links are a bonus.
- **Consequence:** The links in the eval report break within weeks of publishing.

### M12. FR-22 and FR-41 use the Critic to check tone, but the Critic is deferred
- **Location:** FR-41, FR-22, §6.0
- **Problem:** In Phase 1 nothing checks the tone of a Draft before the DM sees it. Only the eval judge does, after the fact.
- **Fix:** Say this plainly in Phase 1, or move a cheap tone rubric into the eval only.
- **Consequence:** Phase 1 claims about tone in the README have nothing behind them.

---

## Low

### L1. The Risk banding table has gaps
- **Location:** FR-12
- **Problem:** Scores 13, 14, 17–19 and 21–24 do not appear in the table. They cannot occur as products of 1–5 × 1–5. But because the bands are configurable (NFR-3), a config could leave a real score without a band.
- **Fix:** Add a config validator that checks every one of the 25 cells gets exactly one level.

### L2. The EU AI Act date may change
- **Location:** G-1 ("applying from 2 Dec 2027")
- **Problem:** The application date of the high-risk obligations has been subject to postponement proposals.
- **Fix:** Re-check the date and its source before publishing, and cite the instrument.

### L3. The FR-20 bullets sit outside the Consequences list
- **Location:** FR-20
- **Problem:** The send-copy bullets come after a blank line and read as a separate block.
- **Fix:** Merge them into one Consequences list.

### L4. "~15 words" cannot be checked automatically
- **Location:** FR-19, FR-27
- **Fix:** State a hard cap, for example ≤ 15 words.

### L5. Why three LLM analysts instead of one?
- **Location:** F2, engineering guidelines §2.1 ("workflow first")
- **Problem:** An architect will ask why three LLM analysts are needed when the judgments are narrow.
- **Fix:** Add a sixth ADR, or a paragraph in ADR 1, that justifies the analyst split, ideally with a measured comparison against a single agent.

### L6. Open Q10, who designs the template, blocks FR-18 "opens without repair prompts"
- **Location:** FR-18, Open Q10
- **Problem:** Testing in Keynote requires a Mac and a manual check.
- **Fix:** Use a minimal python-pptx default-based template in Phase 1, and make "opens in PowerPoint/Keynote" a manual release checklist item rather than a test.

---

## Verification-gap lens summary

There is no code or tests yet (empty scaffold, no commits), so this lens checked whether each requirement's stated test would fail if the behavior broke. Gaps found, by shape:
- **Broken verification** (the test would pass while the behavior is broken): C1, C4, H3, H4, H8, H9
- **Missing adoption** (a stated dependency is not built): C3, H5, M1, M6
- **Regression or other:** H1, H2, H7

## Overlap note

C1, C4 and H8 all concern one theme: the person who writes the test also writes the thing being tested, and the rules for scoring are not fixed before results exist. Fixing C1 (held-out set) and C4 (matcher written first) together would remove most of the "eval passes, product is bad" risk.
