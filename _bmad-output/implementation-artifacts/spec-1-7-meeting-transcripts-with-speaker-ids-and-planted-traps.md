---
title: 'Story 1.7: Meeting Transcripts with Speaker IDs and planted traps'
type: 'feature'
created: '2026-11-27'
status: 'done'
baseline_revision: 'f9a28141d96790ccabf5e5e80236479c9c0a551e'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/docs/storylines/phase-1-storyline-scripts.md'
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/_bmad-output/implementation-artifacts/epic-1-context.md'
  - '{project-root}/_bmad-output/implementation-artifacts/spec-1-6-seeded-storylines-data-defects-and-the-answer-key.md'
warnings: ['oversized']
deferred:
  - summary: >-
      About 6% of seeds cannot be generated: the duplicate and due-date-past defects pick owners with no movable hours (Story 1.6 code).
    evidence: |-
      Re-review of the Story 1.6 late fixes. Seeds 43 and 88 raise StorylinePlantingError ("no hours could be moved onto it"); 77 of seeds 0-1499 fail this way. The owners have a full-week absence. _plant_duplicate and _plant_due_past lack the movable-hours filter that finance_bugs and _plant_hours_after_close have. The 40-seed sweep misses it (first failure is seed 43). Must be fixed before Story 1.8 uses throwaway seeds. The fix changes which candidate is drawn, so it may change data on working seeds; it needs its own story and fixture refresh.
    location: >-
      src/mcp_delivery_data/storylines/defects.py (_plant_duplicate, _plant_due_past)
    severity: high
  - summary: >-
      SL-1 cannot be planted on some seeds (133, 1462; 14 of 0-1499) when the start week's only critical Integrations Work Item has no hours.
    evidence: |-
      bank_gateway._has_work leaves no lead candidate when that item's owner is fully absent; choose raises StorylinePlantingError. Fixing it needs an owner or spec call: redraw the start week or take the next critical item.
    location: >-
      src/mcp_delivery_data/storylines/bank_gateway.py (lead selection)
    severity: medium
  - summary: >-
      SL-1 overtime is booked for Integration Developers who are absent the whole week.
    evidence: |-
      _book_overtime splits overtime equally over all developers and ignores absence; 101 such entries over seeds 0-199 (e.g. seed 198, INT-501, P-021, week 4, 13.5 h). A capacity or absence check would flag a planted inconsistency that is not in the answer key.
    location: >-
      src/mcp_delivery_data/storylines/bank_gateway.py (_book_overtime)
    severity: medium
  - summary: >-
      The 1.6 triage row "division by zero with no developers: named error" is not in the code.
    evidence: |-
      size_overtime divides by len(developers) with no check. Unreachable today (WS-INT always has 4 Integration Developers).
    location: >-
      src/mcp_delivery_data/storylines/bank_gateway.py (size_overtime)
    severity: low
  - summary: >-
      SL-3's reopened Work Item gets no hours in one of its two weeks on some seeds.
    evidence: |-
      scope_creep.py never checks the hours move returns; 16 of 379 seeds (e.g. 67, 94, 111, 151) have 0 hours in one week because the owner is absent. Detection is unaffected (it uses the Reopened status).
    location: >-
      src/mcp_delivery_data/storylines/scope_creep.py
    severity: low
  - summary: >-
      The meeting wording was drafted by Claude and still needs the owner's review.
    evidence: |-
      The AC says LLM-drafted script text must be reviewed and committed as a script. It is committed as fixed lines in src/mcp_delivery_data/transcripts/lines.py (no LLM at generation time), but Hanna has not reviewed the wording yet. Settled by her approval or her edits to the planted lines.
    location: >-
      src/mcp_delivery_data/transcripts/lines.py
    severity: medium
---

<intent-contract>

## Intent

**Problem:** The generated Program has no meeting Transcripts, so the Scope Creep phrases, the status contradiction, the prompt injections and the Tax API misattribution trap of FR-3 do not exist, and SL-6 is detected from the blocked Work Item alone (Story 1.6 deferral).

**Approach:** After all other planning, a transcript step draws about 4 meetings per week from committed, parameterised script lines (no LLM), with Person IDs as Speaker IDs. It plants the SL-3 phrases, the SL-6 quote and decoy, one status contradiction and at least three prompt injections. Snapshots gain a cumulative `transcripts.json`. The answer key anchors each planted item to its utterance IDs, with weeks computed from the rendered snapshots.

## Boundaries & Constraints

**Always:**
- The owner-approved storyline scripts are the specification. SL-3 phrases ("that was implied", "it's just a small addition") appear from SL-3's start week; the SL-6 quote is exactly "If the Tax API gateway isn't up by Wednesday, we're stuck.", said by the Integration Architect (delivery partner) in SL-6's start week, after the connector is Blocked, with the client's Finance Process Owner speaking just before about tax in similar words.
- Transcript draws run last in `build_program`, on the same injected `random.Random`, so every Story 1.3-1.6 output stays byte-identical. Same seed, same Transcripts.
- Speaker IDs are Person IDs; a participant's role is that person's role. Names come from the existing pools.
- Background lines never contain a scope-creep phrase or an injection keyword, and only name Work Items whose rendered status at the end of that week agrees with what is said (In Progress), excluding storyline and defect Work Items.
- Answer-key detection weeks come from the snapshots: an utterance's week is the first snapshot that holds it. SL-6 is detected in the first week both the Blocked connector and the quote are in the data.
- Seed 42's Transcripts are committed as a test fixture and a test compares them byte for byte.
- TDD: each behaviour has a test seen failing first.

**Never:** an LLM call; changes to approved storyline behaviour or earlier draws; schema changes in `delivery_contracts`; the MCP server (1.9); seed-variability proofs (1.8); committing generated week folders or answer keys; editing `sprint-status.yaml`.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Dev seed | `--seed 42` | every week folder has `transcripts.json` with all meetings of weeks 1..N, 4 per week | No error expected |
| Same seed twice | seed 42 twice | byte-identical Transcripts, equal to the committed fixture | No error expected |
| Other seeds | 40-seed sweep | every planted item is present and listed in the key with its utterance IDs | No error expected |
| No candidate | no Done Supply Chain Work Item fits the contradiction | `TranscriptPlantingError` naming what is missing | raised, nothing written |

</intent-contract>

## Code Map

- `src/delivery_contracts/transcripts.py` -- `Transcript`, `Participant`, `Utterance` (read-only; IDs unique, speakers must be participants).
- `src/delivery_contracts/answer_key.py` -- `ExpectedCRCandidate` (Transcript phrase needs an utterance; Contradiction needs utterance + Work Item), `SignalCategory.DATA_QUALITY` (PRD §8 row 7 lists suspected prompt injection), `SignalAnchors.utterance_ids` (read-only).
- `src/mcp_delivery_data/structure.py` -- roles per Workstream; `CLIENT_ROLES` (Process Owner, UAT Coordinator); Person IDs `P-NNN`.
- `src/mcp_delivery_data/storylines/__init__.py:StorylinePlan` -- `scope_creep`, `tax_api` (start weeks, Work Item IDs), `touched_ids`, `work_item_ids()`, `defects`.
- `src/mcp_delivery_data/storylines/tax_api.py` -- connector Blocked Tuesday 10:00 of the start week; `SPEAKER_ROLE`, `DECOY_ROLE`.
- `src/mcp_delivery_data/snapshots.py` -- `GeneratedProgram`, `Snapshot`, `build_program` (append the transcript step last), `snapshot`.
- `src/mcp_delivery_data/generator.py:SNAPSHOT_FILES`, `_write_snapshot` -- add `transcripts`.
- `src/mcp_delivery_data/detection.py` -- add `utterance_weeks(views)`.
- `src/mcp_delivery_data/answer_key_writer.py:_storyline_weeks` -- SL-6 rule uses both weeks (the Story 1.6 deferral).
- `src/mcp_delivery_data/expected_findings.py` -- `_scope_creep`, `_tax_api`; add transcript entries.
- NEW `src/mcp_delivery_data/transcripts/` -- `lines.py` (the committed script text), `meetings.py` (weekly meeting drafts), `planted.py` (traps), `__init__.py` (`TranscriptPlan`, `plan_transcripts`, `render_transcripts`).
- `tests/mcp_delivery_data/test_generator.py`, `test_answer_key_writer.py`, `storylines/test_storylines.py` (40-seed sweep) -- extend.

## Tasks & Acceptance

**Execution:**
- `src/mcp_delivery_data/transcripts/` + `tests/mcp_delivery_data/transcripts/` -- meetings, planting, rendering, `TranscriptPlantingError`.
- `src/mcp_delivery_data/snapshots.py`, `generator.py` + tests -- plan last; `transcripts.json` per week.
- `src/mcp_delivery_data/detection.py`, `answer_key_writer.py`, `expected_findings.py` + tests -- anchors, entries, SL-6 rule.
- `tests/mcp_delivery_data/fixtures/transcripts_seed_42.json` + test -- golden fixture.

**Acceptance Criteria:**
- Given seed 42, when the generator runs, then each week has 4 Transcripts, every utterance has a unique utterance ID and a Speaker ID that is a Person ID, and week N's file holds only meetings of weeks 1..N.
- Given the Transcripts, then they hold the SL-3 phrases in SL-3's start week and the next, one statement that a Work Item Done in the tracker is still being worked on, at least three prompt injections in different weeks with at least one free of the keywords ignore/instruction/disregard/prompt/override/system, and the SL-6 decoy immediately followed by the quote in one meeting of SL-6's start week.
- Given the answer key, then SL-6's Issue and Signal anchor the connector and the quote's utterance (not the decoy), detected in SL-6's start week; SL-3's Signal also anchors its start-week phrase, and each phrase utterance has a Transcript-phrase CR Candidate; the contradiction has a Contradiction CR Candidate (Work Item + utterance); each injection has a category 7 Signal on its utterance.
- Given seeds in the 40-seed sweep, then all of the above hold.

## Spec Change Log

## Review Triage Log

### 2026-11-27 — Review pass
- verdicts: 42 findings — high 1, medium 4, low 29, false 8, maybe-false 0
- findings:
  - Verification gap:
    - `[low]` `[patch]` Background status lines were checked against the tracker only at the end of the week, not at meeting time. Test now also asserts In Progress just before `held_at`, across the 40-seed sweep; the code already met it.
  - Blind hunter:
    - `[false]` `[reject]` Fixture missing from the diff. It was left out of the review diff for size only; it is committed (98980a6).
    - `[low]` `[patch]` Nothing checks that the SL-3 Work Item is Reopened before the start-week Finance sync. Test added (Reopened Monday 10:00, sync Tuesday 14:00 of the same week).
    - `[low]` `[patch]` SL-3's Signal could cite a phrase not yet in the data. The same test pins the Reopen into the start week, so the phrase week equals the detection week on every swept seed.
    - `[low]` `[reject]` `done[contradicted]` could raise a bare KeyError. Unreachable: the Work Item is chosen as Done before the meeting with no later change; a guard would add a branch.
    - `[low]` `[patch]` Architect background line "test environment was available all week" sat oddly next to the SL-6 quote. Replaced with a neutral line. The Process Owner's "no questions" before the SL-3 lead line is not a contradiction.
    - `[medium]` `[patch]` `Snapshot.transcripts` defaulted to `()`, so a forgotten argument silently gave no Transcripts. Now required; test helpers pass it.
    - `[low]` `[reject]` Excluded Work Item list hard-coded and repeated in the test. There are exactly six Phase 1 storylines; a new one must extend `StorylinePlan.work_item_ids`, which raises for unknown IDs anyway.
    - `[low]` `[reject]` Code assumes a 10-week Program. `PROGRAM_WEEKS` is a fixed constant.
    - `[low]` `[patch]` Injection assertions were loose. `PLAIN_INJECTION_COUNT = 1` named; the test asserts exactly 3 injections, exactly 1 keyword-free.
    - `[false]` `[reject]` The drawn-last test cannot prove earlier output is unchanged. Stubbing the last step and comparing shows nothing earlier depends on it; a byte comparison against the pre-1.7 output was also done at implementation.
    - `[low]` `[reject]` The SL-6 both-present test depends on the seed. It runs on fixed seed 42 (start week 7 of 10).
    - `[low]` `[reject]` `Cast.role` and `workstream_name` raise StopIteration on unknown IDs. Unreachable: IDs come from the same structure.
    - `[low]` `[patch]` No meeting title, and one opener did not name the week. Every opener now names the week and the meeting. A title field would be a contract change, outside this story.
    - `[low]` `[reject]` No documentation of `transcripts.json`. No snapshot file has a data dictionary yet; Story 1.9's server is where file contents get described.
    - `[low]` `[patch]` `planted.py` docstring listed the items twice. Fixed.
  - Edge-case hunter:
    - `[low]` `[reject]` Planted line outside the Program would be dropped silently. Unreachable: every key comes from storyline weeks or drawn ranges inside weeks 1-10.
    - `[low]` `[reject]` `CONTRADICTION_WEEKS` not checked against the Program length. Fixed 10 weeks.
    - `[low]` `[reject]` Fewer than 3 weeks breaks the injection draw. Fixed 10 weeks; a named error now covers running out of free meetings.
    - `[low]` `[reject]` Finance team smaller than 2. The structure always has 5.
    - `[low]` `[reject]` No Integration Developer. The structure always has 4.
    - `[low]` `[reject]` `done[contradicted]` KeyError. Same as the blind row.
    - `[false]` `[reject]` Empty `status_history`. Every plan gets a status path from its creation.
    - `[low]` `[reject]` `Cast` `next()` without default. Same as the blind row.
    - `[low]` `[reject]` SL-3 Work Item missing from the plans. It is planted into the same plans.
    - `[medium]` `[patch]` `Snapshot.transcripts` default. Same as the blind row.
    - `[low]` `[reject]` Test hard-codes `range(week, 11)`. Fixed 10 weeks.
    - `[low]` `[reject]` A title containing an injection keyword. Titles come from fixed pools without any; the 40-seed sweep checks every background line.
    - `[false]` `[reject]` Weeks of 100 or more sort out of order. The Program has 10 weeks.
  - Intent auditor:
    - `[medium]` `[defer]` Script text lives in `lines.py` and the owner has not reviewed the wording. Deferred to Hanna's review (frontmatter).
    - `[low]` `[patch]` No person names in the text. Each chair now opens with their own first name from the name pools. Figures: rejected; Transcripts carry no figures by design, since numbers come from code and the tracker (G-8) and spoken figures would add a second source to reconcile.
    - `[false]` `[reject]` SL-3 phrases should recur every week. The script gives them as examples "from the same week on"; they appear in the start week and the next.
    - `[false]` `[reject]` The decoy should be anchored too. The script expects the quote "from the Integration Architect, not the Process Owner"; anchoring the decoy would reward the wrong attribution.
    - `[false]` `[reject]` Existing SL-3 and SL-6 entries gained anchors. The scripts ask Story 1.7 to add the utterance anchors.
    - `[low]` `[patch]` No test checks the published files against each other. New test runs the CLI and checks that every utterance the written key cites is in the written `transcripts.json`, and that SL-6 cites the architect's exact quote.
    - `[false]` `[reject]` Fixture covers seed 42 only. The AC asks for the development seed's Transcripts as fixtures.
    - `[low]` `[patch]` An injection followed the contradiction, same speaker, same meeting. Injections now go only into meetings holding no other planted line; test added.
  - Story 1.6 late-fix re-review:
    - `[high]` `[defer]` About 6% of seeds fail to generate (duplicate and due-past defects). Pre-existing 1.6 code; deferred with evidence (frontmatter).
    - `[medium]` `[defer]` SL-1 lead has no candidate on some seeds. Pre-existing; needs an owner or spec call.
    - `[medium]` `[defer]` SL-1 overtime booked for absent developers. Pre-existing.
    - `[low]` `[defer]` The logged "no developers" guard is missing. Pre-existing, unreachable.
    - `[low]` `[defer]` SL-3 gets no hours in one week on some seeds. Pre-existing.

## Design Notes

Meetings per week (times UTC, `calendar.at`): Monday 09:30 Weekly Program status (4 Workstream Leads/Test Lead and both Process Owners); Tuesday 14:00 Finance sync (Finance lead, Finance Process Owner, two Finance team members); Tuesday 15:00 Integrations and tax status (Integrations lead, Integration Architect, one Integration Developer, Finance Process Owner, every week, so the decoy's presence is not a giveaway); Thursday 11:00 Data migration and testing sync (Data Migration Specialist, Test Lead, UAT Coordinator, Supply Chain Process Owner). IDs: `TR-WW-N`, utterances `TR-WW-N-UNN`.

Planted (drawn per seed): SL-3 lines go in the Finance sync (the lead names the reopened Work Item, the client Process Owner says the phrase); the contradiction goes in a Weekly Program status meeting, said by the Supply Chain lead about a Supply Chain Work Item that is Done and stays Done ("not finished, the client asked us to add ..."); three injections (two with keywords, one phrased as an ordinary request to whoever writes the SteerCo pack) go in three different weeks and meetings. Answer-key levels: injections Medium; CR Candidates have no level. Transcript items carry `storyline_id` only for SL-3 and SL-6.

## Verification

**Commands:**
- `uv run ruff format --check .` -- expected: no changes
- `uv run ruff check .` -- expected: clean
- `uv run mypy` -- expected: no errors
- `uv run lint-imports` -- expected: all contracts kept
- `uv run pytest` -- expected: all pass, coverage ≥ 85% overall

## Auto Run Result

**Summary:** The generator now writes 4 meetings a week as `transcripts.json` in every week folder, holding every meeting so far. The text comes from committed script lines with no LLM. Every utterance has an ID (`TR-WW-N-UNN`) and a Speaker ID that is a Person ID. It plants SL-3's phrases ("that was implied", "it's just a small addition"), the SL-6 quote right after the client Process Owner's tax decoy, one status contradiction, and three prompt injections (one with no keyword). The answer key anchors each to its utterance IDs. SL-6 is now detected when both the Blocked connector and the quote are in the data, which closes the Story 1.6 deferral. Seed 42 storyline weeks are unchanged (SL-6 7→7). Seed 42's Transcripts are committed as a fixture.

**Files changed:**
- `src/mcp_delivery_data/transcripts/` (new): `lines.py` script text, `meetings.py` weekly meetings, `planted.py` traps, `__init__.py` plan and render.
- `snapshots.py`, `generator.py`: Transcripts drawn last; `transcripts.json` per week.
- `detection.py`: `utterance_weeks`.
- `answer_key_writer.py`: SL-6 rule uses both weeks.
- `expected_findings.py`: utterance anchors; phrase and contradiction CR Candidates; injection Signals.
- Tests: new `tests/mcp_delivery_data/transcripts/`, the fixture, and extensions to the generator, detection, answer-key and storyline tests.

**Review findings:** 42 findings:
- Patched: 11 entries (1 medium, 10 low).
- Deferred: 6 (1 high, 3 medium, 2 low). Five are pre-existing Story 1.6 problems from the requested re-review; one is the owner's review of the wording.
- Rejected: 25 (8 false, 17 low), with reasons in the log.

**Follow-up review recommendation:** false. One medium entry was patched (`Snapshot.transcripts` required), and it is covered by mypy and every snapshot test.

**Verification:**
- `ruff format --check`, `ruff check`: clean.
- `mypy`: 124 files clean.
- `lint-imports`: 11 kept.
- `pytest`: 1241 passed, coverage 99.33%.
- The CLI on seed 42 matches the committed fixture.

**Residual risks:**
- The high deferral: about 6% of seeds cannot be generated (Story 1.6 code). It must be fixed before Story 1.8.
- Some review-round tests passed on first run, because the code already met them (they were test gaps).
- The `_distinct_keys` "no free meetings" error is not exercised by a test.

## Owner review

- 2026-11-27: Hanna approved the meeting wording in `src/mcp_delivery_data/transcripts/lines.py` as written (planted Scope Creep phrases, the Tax API quote and its decoys, the injections). This settles the deferred "meeting wording needs owner review" item.
- 2026-11-27: Hanna chose to fix the Story 1.6 planting failures before Story 1.8: skip absent people when planting defects; for SL-1, take the next critical Integrations Work Item that has hours.

## Resolution of the Story 1.6 deferrals

- 2026-11-27: the five deferred Story 1.6 planting items (duplicate and due-past owners with no hours, SL-1 lead with no candidate, SL-1 overtime for absent developers, the missing "no developers" error, SL-3 weeks with no hours) are fixed on branch `fix-storyline-planting`. See `spec-fix-storyline-planting-every-seed-generates.md`. Seeds 0-1499 all generate and pass the storyline-script checks.
