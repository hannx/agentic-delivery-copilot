---
title: Phase 1 build waves
date: 2026-11-26
---

# Phase 1 build waves

Owner decision (2026-11-26): stories are built in parallel waves. Each story runs in its own session and git worktree with `bmad-build-auto` (TDD, subagent review). The coordinating session merges each branch into `main` after the full checks pass on the merged result. Only the coordinator updates `sprint-status.yaml`. The owner gets one plain-language walkthrough per wave.

A story joins a wave only when everything it reads already exists on `main`. Two stories in one wave never own the same module; where they share a file (`pyproject.toml`, package `__init__`), the coordinator resolves the merge.

| Wave | Stories in parallel | Why they are independent |
| --- | --- | --- |
| 0 | 1.1 | Scaffold; everything needs it |
| 1 | 1.2, 3.1 | 1.2 is the data model; 3.1 is LLMPort and the Skill-loading spike, which need only the scaffold |
| 2 | 1.3, 2.3 | 1.3 generates the Program; 2.3 is the Signal model and link function, which need only `delivery_contracts` |
| 3 | 1.4, 1.5, 3.3 | Finance and context data extend the generator in separate modules; 3.3 redaction needs the name pools from 1.3 |
| 4 | 1.6 | Storylines and answer key; **owner reviews the detection-week rules** |
| 5 | 1.7 | Transcripts need the storylines |
| 6 | 1.8, 1.9 | Variability tests and the MCP server both read finished data |
| 7 | 2.1 | Config and Weekly Run command; needs the MCP server |
| 8 | 2.2 | Run Report page; every later section plugs into it |
| 9 | 2.4 | Fact Registry, the compute step and code-raised Signals; 2.5 and 2.6 register facts in it and 2.7 and 2.8 raise Signals through it, so it lands first (re-planned 2026-11-29 under the rule above) |
| 10 | 2.5, 2.6, 2.7, 2.8 | Each adds its own domain functions, facts or Signals and its own Run Report section (separate template partials) |
| 11 | 2.9 | Finalise and trends need all facts |

### Epic 3 waves (planned 2026-12-01, after Epic 2 merged)

3.1 and 3.3 are already done.

| Wave | Stories in parallel | Why |
| --- | --- | --- |
| 12 | 3.2 | Error Log model, guard hooks and spend cap; 3.4 writes Error Log entries and every later agent call runs behind the guards |
| 13 | 3.4, 3.5 | 3.4 marks source text and flags keyword injections by code. 3.5 builds the Risk Analyst and owns the shared analyst output schema, including the field for injections code missed (3.4's AC) and the fact/inference/hypothesis label. **Owner step:** approve the RAID anchor texts and impact thresholds |
| 13b | 4.1, 6.1 | Added 2026-12-01 at the owner's request for more parallel work: neither needs Story 3.5. 4.1 scores code-raised Signals with the 2.3 matcher and 2.9 finalisation; 6.1 adds query tools that register facts in the 2.4 Fact Registry |
| 14 | 3.6, 3.7 | Finance and Scope Analysts reuse 3.5's schema; separate prompts, checks and modules. 3.6's `no_literal_numbers` check is reused by 3.9 |
| 15 | 3.8 | Runs the three analysts in parallel, merges and links Signals, "Cannot assess" RAG rule. **Owner step:** one real run with her API key (5-15 minutes, costs money) |
| 16 | 3.9 | Verification gate over the merged Signals, with the revise loop |
| 16b | 5.1 | Added 2026-12-01 at the owner's request to use the day's budget: Overrides need only the RAG Statuses, Risks, Signals and CR Candidates that 3.8 now produces, not the gate |
| 18 | 6.2, 4.2 | Added 2026-12-02 at the owner's request: both need only the 3.9 gate and 6.1 query tools (6.2) or the 4.1 scorer and 3.9 gate (4.2). 6.2 owns the Follow-up Run; 4.2 owns new eval scorers under `evals/` |
| 19 | 6.3 | Added 2026-12-02 at the owner's request (budget to 40% weekly): scores the Follow-up Run (6.2) with the eval runner (4.1, 4.2) |
| 19b | 5.8, 7.3 | Added 2026-12-02 at the owner's request (pause at 60% weekly): 5.8 writes person-caught Error Log entries (3.2) and counts them in the eval; 7.3 is a docs-only note. Neither owns 6.3's files. **Owner step (7.3):** review the note |
| 20 | 4.4, 7.4 | Added 2026-12-02 at the owner's request: 4.4 adds `--smoke` and repeat aggregation to the eval runner (4.1, 4.2, 6.3); 7.4 is docs only (ADRs and the README architecture section) |
| 21 | 4.5, 7.6 | Added 2026-12-02 at the owner's request: 4.5 generates `evals/report.md` from stored eval results (judge and held-out columns marked not run yet); 7.6 is docs only (build-log write-ups of caught failures) |
| 22 | fix: reported injection becomes a Signal; 5.2 prep: draft visual standard | Added 2026-12-02 at the owner's request ("go on"): the fix closes a product gap found in 4.2 (an analyst-reported injection never became a Signal); the visual standard is the owner-approval input 5.2 needs before it starts |
| 23 | 5.2 | Started 2026-12-02 on the owner's "Start wave 23", after she approved the SteerCo visual standard as drafted. 5.2 owns the pptx adapter under ArtifactPort and the pack model it renders; no other story is in flight |
| 24 | 5.3 | Started 2026-12-03 on the owner's "Start wave 24". Reads 5.2's pack model (merged); 5.3 owns the Pack writer agent, its prompt and the SteerCo guideline Skill file; no other story is in flight |
| 25 | 5.4, 5.5 | Started 2026-12-03 on the owner's "Start wave 25". Both read 5.3's Pack writer (merged). 5.4 owns the cover message (new module); 5.5 owns the client-safe and number checks and the pack revise loop. 5.5 checks any client text it is given; the coordinator wires 5.4's cover message into 5.5's checks after both merge. 5.5's judge-scored tone eval waits for 4.3 |
| 26 | 5.6 | Started 2026-12-03 on the owner's "let's do 1 more story" (weekly usage 59%, one story only). Reads 5.3's Pack writer and 5.5's checks (merged); 5.6 owns the pack editor call, numbered versions under `review/` and the edit log. 5.7 (finalise, send copy) follows and uses its versions and edit log. Merged 2c3c69c on 2026-12-03 |
| 27 | 5.7 | Started 2026-12-04 on the owner's "Start wave 27". Reads 5.5's checks and 5.6's versions and edit log (merged). 5.7 owns readiness checks, pack finalisation and the send copy, and also the missing step that saves a drafted pack into a real run (no other story owns it). Merged 3bf2e25 on 2026-12-04 |
| 28 | 4.3, then 3.10 | Started 2026-12-04 on the owner's "go on" (spend line waived for the day). 4.3 works in `evals/` and runs beside 5.7. 3.10 changes the gate, the Weekly Run wiring and the Run Report, which 5.7 also changes, so it starts after 5.7 merges. **Owner steps:** label 30-50 judge examples (4.3) and 20-30 Claim-source pairs (3.10). Merged on 2026-12-04: 4.3 (f3752bb), 3.10 (d1fa8cc) |
| 29 | 7.1, 7.7 | Started 2026-12-06 on the owner's "go on" (new budget week). 7.1 owns `copilot demo`, the replay of recorded runs, the CI demo job and the re-recording procedure; the owner records the real runs later. 7.7 owns the README first screen and the autonomy diagram; the owner records the GIF from the demo. Both touch the README: 7.1 adds only a short Demo section, 7.7 owns the top of the page. Merged on 2026-12-07: 7.7 (566b324), 7.1 (898c2b7) |
| 30 | 7.5 | Started 2026-12-07 on the owner's "Yes, start 7.5". 7.5 owns the README Traces section, the procedure to capture a trace where a Claim fails the verification gate and is revised, and the check that a published trace or screenshot holds no credential or personal data. Built and tested on the fake model with no paid calls. **Owner step:** do one traced real run and publish the trace or screenshots. Merged 0efc087 on 2026-12-07 |
| 31 | 5.9 | Started 2026-12-07 on the owner's "Start 5.9" (spec approved by the owner: "approve"). Runs beside 7.5 (wave 30), which does not touch the Pack. 5.9 owns the restyle of `adapters/steerco_template.py` to the consulting palette and Georgia titles, status dots with words, a 12 pt minimum, three new readiness checks in `domain/pack_readiness.py`, and `docs/steerco-visual-standard.md`. **Owner step:** open the restyled .pptx and check the look. Merged 2036b59 on 2026-12-07 |
| 17 | 3.10 | Citation support verifier enters 3.9's revise loop. **Owner step:** label 20-30 Claim-source pairs |

Epics 4 to 7 are planned into waves when Epic 3 is merged.

Epics 3 to 7 are planned into waves when Epic 2 is merged, from the stories' actual dependencies at that point. Stories with an owner step (1.6, 3.5, 3.8, 3.10, 4.1, 4.3, 5.2, 7.1, 7.2) pause their track until the owner acts.
