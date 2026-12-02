---
title: 'Story 7.3: Operating model note'
type: 'feature'
created: '2026-12-02'
status: 'done'
baseline_revision: 'cdf551be069f22d30c959d2c753483993bfc8f5f'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/_bmad-output/implementation-artifacts/epic-7-context.md'
warnings: []
deferred: []
---

<intent-contract>

## Intent

**Problem:** A Head of AI Operations (UJ-3) reading the repository finds no document on who decides what, the weekly rhythm, how adoption and value are measured, or what must be in place before real data. Without it the project reads as "just another agent" (FR-56 to FR-62).

**Approach:** Write `docs/operating-model.md` (2–3 pages, plain short English) from PRD §4.9, §7, §8 and the business-case research, citing the code that already enforces each guardrail, and marking every unmeasured number as a placeholder with its source or `[ASSUMPTION]`.

## Boundaries & Constraints

**Always:**
- Contents, in this order: RACI for the 7 Signal Categories + escalation policy; G-1 to G-8 each with a one-line reason; weekly rhythm with time per role `[ASSUMPTION]`; adoption metrics and counter-metrics, each linked to its SM in the PRD; business case Value = A + B − C, margin (B) first, with the freed-time caveat (Dillon et al. 2025; Gartner 2026: 21%); time-baseline protocol with an empty template; monthly pulse survey; meeting-hygiene rule linked to G-5 and FR-39; readiness checklist for real data, a source per item.
- Capacity A written exactly as: net hours per week = frequency × (time now − time with the copilot − review time) − upkeep. Payback period = setup hours ÷ net hours per week. Review time and upkeep are separate lines in the template.
- Every number is a measured result (with its source) or a placeholder labelled with its source or `[ASSUMPTION]`. PRD caps and config thresholds are labelled as such, not as results.
- Use PRD glossary terms (Signal, Signal Category, Override, Draft, Run Report, SteerCo Pack, Tech Lead Digest, Correction, Standing Rule, Error Log, Claim, Citation, Speaker ID).
- Be honest about status: say which parts exist in code today and which are Phase 2 (Slack/Tech Lead Digest = Epic 8, Standing Rules = Epic 9, client-safe check = Story 5.5, technical telemetry = Vision).
- Relative links only (repo is public).

**Never:**
- No real career figures, margins, client data or real names; leave out the PRD's unmeasured DM reporting-hours figure (it may be the owner's own number).
- No local folder paths. No code changes. Do not edit `sprint-status.yaml`.
- No invented eval results: no eval report exists yet (Stories 4.5, 7.2).

</intent-contract>

## Code Map

- `src/delivery_contracts/answer_key.py:26` -- `SignalCategory`, the 7 rows of the routing matrix; RACI rows must match these names/order.
- `src/delivery_copilot/domain/people_checks.py:68,84` -- G-1: `no_person_named`, `no_person_evaluated`.
- `src/delivery_copilot/domain/claim_checks.py:147,168,216` -- G-5/FR-39: `citations_exist`, `speaker_ids_match`, `quotes_match`.
- `src/delivery_copilot/application/verification_gate.py` -- G-5/FR-40: revise at most twice, then unverified.
- `src/delivery_copilot/domain/overrides.py:64,224` -- G-4: Override with reason, role, time, computed direction; `direction_counts` feeds SM-C1.
- `src/delivery_copilot/domain/number_checks.py:163` -- G-8: `no_literal_numbers`; facts come from `domain/compute*.py`.
- `src/delivery_contracts/error_log.py:49` -- Error Log entry (G-5, SM-C3).
- `src/delivery_copilot/domain/guards.py`, `src/delivery_copilot/hooks/guards.py` -- allow-list, write guard, spend cap (FR-38, FR-44, FR-47); SDK adapter refuses tools that reach people (SM-10).
- `src/delivery_copilot/domain/rag_gate.py` -- "Cannot assess" instead of Green over missing data.
- `src/delivery_copilot/domain/injections.py` -- FR-46 injection flags (category 7).
- `config/programs/PRG-ERP.toml` -- thresholds 15%, 1.5×, 1 week (config, not results).
- `evals/eval_config.toml` -- provisional precision 0.8 / recall 0.7, full-eval cap.
- PRD `prd.md` §4.9 (FR-56–62), §7 (SM anchor `#7-success-metrics`), §8 matrix + §8.1 guardrails; `research-business-case-evidence.md` (A, B, C inputs and sources); `research-usefulness-evidence.md` A6 (AI Act Art. 26, Annex III 4(b), CNIL).

## Tasks & Acceptance

**Execution:**
- `docs/operating-model.md` -- create the note with the nine sections above -- FR-56 to FR-62.
- `docs/build-log.md` -- append one row for Story 7.3 in the existing table format -- docs move with code.

**Acceptance Criteria:**
- Given `docs/operating-model.md`, when read, then it holds all nine sections in the order above and is 2–3 pages (about 1,100–1,800 words plus tables).
- Given the RACI, when compared with PRD §8 and `SignalCategory`, then the 7 rows, autonomy levels and recipients match.
- Given each adoption metric and counter-metric, when read, then it links to its SM in the PRD (or, for Signals acted on, to the post-MVP business outcome in §7).
- Given the business case, when read, then B comes before A, A uses the exact net-hours formula, payback = setup hours ÷ net hours per week, and the freed-time caveat cites Dillon et al. 2025 and Gartner 2026.
- Given the time-baseline template, when read, then it is empty and has separate lines for review time, upkeep and setup hours.
- Given the readiness checklist, when read, then every item names a source (regulation article or authority guidance).
- Given the note, when the owner reviews it, then every number is measured (with source) or a placeholder labelled with its source or `[ASSUMPTION]`, and none is a real career figure.
- Given the change, when the five checks run, then ruff format, ruff check, mypy, lint-imports and pytest pass.

## Spec Change Log

## Review Triage Log

### 2026-12-02 — Review pass
- verdicts: 47 findings — high 1, medium 13, low 25, false 8, maybe-false 0 (Blind Hunter 16, Edge Case Hunter 11, Verification Gap 0, Intent Alignment 6 divergences, Accuracy audit 14 non-confirming items; confirmations not counted)
- findings (grouped by root cause; every reviewer row is folded into one line below):
  - `[high]` `[patch]` G-4 reason said reports skew optimistic 60% of the time; source says biased 60%, mostly optimistic (accuracy) — reworded.
  - `[medium]` `[patch]` 3-Alert cap labelled `[PRD cap]` though FR-29 marks per-Workstream counting `[ASSUMPTION]`, and the cap is unbuilt (blind, edge, accuracy) — split labels, marked Epic 8.
  - `[medium]` `[patch]` "Corrections per Alert" linked to SM-C2, a different metric (blind, edge x2, accuracy) — now "no SM yet (FR-58); related: SM-C2", Epic 8.
  - `[medium]` `[patch]` SM-C4 missing and SM-8 never linked (blind, accuracy x2) — added SM-C4 row, SM-8 links in sections 6 and 7.
  - `[medium]` `[patch]` Escalation policy put "every Escalation" in rows 3–5, "only to flag" misfit row 2, no-send claim unlinked (blind, edge) — fixed, linked to domain/guards.py.
  - `[medium]` `[patch]` Template shape did not fit the formula; Manual cells for net hours and payback meaningless; payback undefined at net hours <= 0 (blind, edge x3, accuracy) — per-occurrence rows, totals, n/a cells, "no payback" rule.
  - `[medium]` `[patch]` Over the 2–3 page AC at about 2,200 words (blind, accuracy, intent) — trimmed to about 1,900 words.
  - `[medium]` `[patch]` Outside figures had no traceable public source (blind) — compact Sources list with URLs and both research files linked.
  - `[medium]` `[patch]` "What exists today" incomplete (blind, accuracy) — rewritten from sprint-status and the epic list.
  - `[medium]` `[patch]` Metrics read as live though their data is unbuilt: edit log 5.6, DM misses 5.8, Alerts Epic 8 (blind x2, edge x2, accuracy) — status markers added.
  - `[medium]` `[patch]` Spec requires nine sections; metrics and business case were merged (blind, edge) — split, renumbered.
  - `[medium]` `[patch]` RACI dropped channel and human step and the README must match it (blind) — channel line added, table named as the README source.
  - `[low]` `[patch]` Attribution share 25–50% labelled as an outside benchmark (accuracy) — `[ASSUMPTION]` with research link.
  - `[low]` `[patch]` Row 3 wording, row 5 C cell, row 4 I cell not per §8 (accuracy x2) — PRD wording, "—", "approve the CR".
  - `[low]` `[patch]` G-3 overstated enforcement and restated the rule as its reason (accuracy) — reason and Epic 5 status added.
  - `[low]` `[patch]` French Labour Code without article, CNIL guidance unlinked, 2 Dec 2027 mislabelled as placeholder (blind, accuracy) — L2312-8/L2312-38, link, "postponed ... check status".
  - `[low]` `[patch]` Unlabelled numbers (2 weeks, 1–5) and UJ-1 days (blind, accuracy) — labelled.
  - `[low]` `[patch]` "Copilot users" ambiguous; "Follow-up questions" not a glossary term; Anya not marked fictional (blind, accuracy, intent) — fixed.
  - `[low]` `[patch]` Build-log row claimed a code link for every guardrail and recorded no review (edge, blind) — fixed.
  - `[low]` `[patch]` Line on Tech Lead routing dropped "directly" after the trim (own check vs FR-29) — restored.
  - `[low]` `[reject]` "Data owner" not a glossary term — PRD row 7 itself says "raise it with the owner"; no synonym clash.
  - `[low]` `[reject]` Pulse survey says "this month" not "this week" — correct for a monthly survey.
  - `[low]` `[reject]` Amazon fine later cut by the Conseil d'État — optional detail, the cited point (retention) stands.
  - `[low]` `[reject]` Weekly rhythm omits FR-29 critical-path rule — detail belongs to Epic 8, not the rhythm.
  - `[false]` `[reject]` Spec verification lacks a real-figures grep — fix would edit this build's spec; manual check done instead (no reporting-hours figure, no euro amounts).
  - `[false]` `[reject]` Content checked only by reading (intent) — inherent to a docs story; owner review is the planned check.
  - `[false]` `[reject]` Two `_bmad-output` files outside docs/ (intent) — workflow planning artifacts, not code.
  - `[false]` `[reject]` Extra status and "enforced by" columns beyond the ACs (intent) — required by the spec's honesty rule; descriptive only.
  - `[false]` `[reject]` Definition-of-Done steps not in diff (intent) — review and commit happen in this run; walkthrough is the owner step.
  - `[false]` `[reject]` Anchors unchecked (verification gap, intent) — accuracy audit confirmed both anchors match PRD headings.
  - `[false]` `[reject]` Anya may be a real name (intent) — PRD persona of fictional UJ-1.
  - `[false]` `[reject]` 2 Dec 2027 more cautious than PRD — consistent with the research rating (U).

## Design Notes

Number labels used in the note: `[ASSUMPTION]` (owner to confirm or measure), `[PLACEHOLDER: <source>]` (outside benchmark, context only), `[PRD cap]` / `[config]` (a design limit, not a result). The guardrail table adds a short "enforced by" column with a relative link, so UJ-4 readers can check it, but stays one line per guardrail.

## Verification

**Commands:**
- `uv run ruff format --check .` / `uv run ruff check .` / `uv run mypy` / `uv run lint-imports` / `uv run pytest` -- all pass.
- `grep -n "Users/" docs/operating-model.md` -- no matches.

**Manual checks:**
- Every relative link in the note resolves to an existing file.

## Auto Run Result

Status: done

- **Change:** new `docs/operating-model.md` (about 1,900 words, nine sections: RACI and escalation policy, G-1 to G-8, weekly rhythm, adoption metrics and counter-metrics, business case, time-baseline protocol with empty template, pulse survey, meeting-hygiene rule, readiness checklist, plus sources).
- **Files:** `docs/operating-model.md` (new note); `docs/build-log.md` (Story 7.3 row); this spec; `epic-7-context.md` (compiled Epic 7 context).
- **Review:** 5 layers (Blind Hunter, Edge Case Hunter, Verification Gap, Intent Alignment, accuracy audit against PRD and code). 20 grouped patches applied (1 high, 11 medium, 8 low); 0 deferred; 12 rejected with reasons in the triage log.
- **Follow-up review:** recommended — the high (Keil misquote) and several medium accuracy fixes were applied in a trimming pass; a second accuracy read after the owner's edits is the residual check.
- **Verification:** `ruff format --check`, `ruff check`, `mypy`, `lint-imports` (11 contracts kept), `pytest` (3772 passed, coverage 99.43%) all pass; no `Users/` paths; all relative links resolve.
- **Residual risks:** time per role, attribution share and the RACI C/I cells are the owner's judgement; regulatory article picks are not legal advice; README diagram (Story 7.7) must copy the RACI exactly.
