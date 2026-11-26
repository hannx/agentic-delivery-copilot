# Memlog Audit: PRD Agentic Delivery Copilot

*Audit date: 2026-11-25. Scope: every entry in `.memlog.md` (139 entries, file lines 6–144) checked against `prd.md` and `addendum.md`. No source file was edited. "L" = line number in `.memlog.md`.*

**Statuses:** CAPTURED (reflected in prd.md or addendum.md) · SUPERSEDED (reversed or replaced by a later entry) · SET-ASIDE-OK (event, process or research note, needs no PRD text) · GAP (should be in PRD/addendum but is missing or contradicted).

## Summary

| Status | Count |
|---|---|
| CAPTURED | 99 |
| SUPERSEDED | 16 |
| SET-ASIDE-OK | 15 |
| GAP | 9 |
| **Total** | **139** |

Spot checks requested by the PM, all clean in prd.md: DM review is in the CLI everywhere (F4, NFR-8, UJ-1, FR-65 ADR); no "Weekly Status Report" text remains (but see GAP L95, matrix row 4); no "Morning Digest" remains; no "Team Lead" remains; "one DM leads several teams" is absent from prd.md and both research digests; G-8 is applied in F2, FR-10–16, FR-49, FR-51, §8.1 and the addendum "Scored by" column; Phase 1/Phase 2 split is in §6.0 (but see GAP L136). All § cross-references resolve after the reorder.

## GAP items

| # | Entry | Problem | Where to fix |
|---|---|---|---|
| 1 | L95 Weekly Status Report merged into Run Report | Routing matrix row 4 channel still reads "Weekly DM report before SteerCo" (residue of the merged report, and a synonym the Glossary forbids). Row 4 also names "chats" as a source, which the MVP does not have. | prd.md §8 matrix row 4: channel = Run Report (CR Candidates), then SteerCo Pack CR slide after DM decision; drop "chats" or mark Vision. |
| 2 | L98 Four overridable items | Glossary "Override" and G-4 still define an Override as a change to a RAG Status or Risk Score only; FR-25 allows four (plus Signal false positive, CR Candidate accept/reject). | prd.md §3 Override; §8.1 G-4 wording. |
| 3 | L136 Phase 1 / Phase 2 split | §6.0 is captured, but Phase 1 items depend on Phase 2 features: FR-67 demo mode (Phase 1, "F10 in full except FR-64") replays Tech Lead scripted replies (FR-32, F5) and the quarterly rule review (FR-35, F6); FR-49 golden set requires a case per Standing Rule (F6) and addendum evals 10 and 12 cover Phase 2 features; FR-45 has Tech Leads reporting misses from Slack. | prd.md §6.0 (state FR-67 UJ-2/rule parts and FR-49 rule cases move to Phase 2) or FR-67/FR-49 consequences; addendum eval catalogue: mark Phase 2 rows. |
| 4 | L81 Slack only for Tech Lead; DM review in CLI | addendum.md messaging adapter still lists "request review, receive edits/approvals" as channel operations, from the earlier Slack-review decision. | addendum.md "Messaging channel adapter" bullet: limit to Tech Lead digest/Alerts, buttons/threads, DM Correction confirm/reject. |
| 5 | L28 / L104 Technical telemetry sources are Vision; Alert rule | MVP has no ETL/CI/PR/commit data (F1 generates none), yet matrix row 1, FR-28 ("categories 1 and 2") and UJ-2 path 1 present technical telemetry as MVP content without a Vision note. UJ-2 edge case (CRITICAL "throughput degraded 60%" Alert) does not satisfy the FR-29 Alert rule (critical path AND Burn ≥ 1.5× or blocked Dependency). The MVP slice of UJ-2 (open assumption L30) is defined only for cadence. | prd.md §8 row 1 (Vision note), FR-28 (category 1 empty or limited in MVP), UJ-2 path 1 and edge case (label Vision or align with FR-29), FR-6 storyline 8 detection path. |
| 6 | L22 Corrections feed the DM's view | UJ-2 climax says the Fixing button takes the issue off the unowned-problems list in "Anya's evening summary" (undefined term; should be the Run Report, as FR-30 says). FR-17's content list omits both the unowned-problems list and the client-caused delays line that FR-30 and UJ-2 rely on. | prd.md UJ-2 climax; FR-17 description/consequences. |
| 7 | L69 Seeded data defects | FR-2 seeds "hours logged against the wrong Work Item"; FR-11 code-detected defects list instead "hours booked after a Work Item was closed" (not seeded) and omits the wrong-Work-Item case, while addendum eval 6 says wrong-item hours are scored by code. Detection path for that defect is undefined. | prd.md FR-11 (add the wrong-item case or say it needs analyst judgment) and FR-2 (seed the after-close case); addendum eval 6. |
| 8 | L36 Portfolio needs incl. documented golden-set seeding | All other items captured (FR-55, FR-63, FR-65, FR-66, FR-68), but no FR requires documenting how the golden set is seeded (which storylines, traps, error types and why), which UJ-4's resolution depends on. | prd.md FR-55 consequence (eval report section on golden-set design) or FR-49. |
| 9 | L127 Token-volume cost assumption | The assumption (~0.5–1M input, ~50–100k output tokens per Weekly Run) underpins the eval cost levers but is absent from §11 and the addendum; Open Question 2 covers only model choice. | prd.md §11 (or FR-44 `[ASSUMPTION]`); addendum "Cost levers". |

Other observations (not memlog-driven, low severity): FR-20 consequences are split by a stray blank line; FR-53 says the smoke snapshot is "chosen to contain the most storylines", the addendum says it is chosen for a storyline plus the misattribution trap and the injection.

## Full entry table

| L | Entry gist | Status | Where / why |
|---|---|---|---|
| 6 | PRD run started, brief registered | SET-ASIDE-OK | Event; brief in frontmatter `inputs`. |
| 7 | Coaching mode chosen | SET-ASIDE-OK | Process. |
| 8 | Journey-led, persona inline in UJs | CAPTURED | §2.3 (no standalone persona section). |
| 9 | UJ-1 captured | SET-ASIDE-OK | Event; content in §2.3 UJ-1. |
| 10 | Synthetic transcripts with speaker IDs | CAPTURED | FR-3, Glossary Transcript/Speaker ID. |
| 11 | Follow-up questions as extra runs; demo reply simulated | CAPTURED | FR-10, UJ-1 step 4. |
| 12 | DM standing rules persist | CAPTURED | F6, FR-33/34. |
| 13 | Copilot sends to recipients itself | SUPERSEDED | By L31 (copilot never sends). |
| 14 | Demo <3 min machine time | SUPERSEDED | By L78 (5–15 min); FR-9. |
| 15 | Review and send-approval in Slack | SUPERSEDED | By L56, then L74/L81 (DM review in CLI). |
| 16 | Final send via Slack (assumption) | SUPERSEDED | By L31. |
| 17 | Rules carry rationale, author role, date | CAPTURED | FR-33, Glossary Standing Rule, §1. |
| 18 | Final send to Slack channel confirmed | SUPERSEDED | By L31. |
| 19 | UJ-2 scope: TL updates + action signals | CAPTURED | UJ-2. |
| 20 | UJ-2 captured | SET-ASIDE-OK | Event. |
| 21 | Two autonomy tiers | CAPTURED | UJ-2 step 2, §8 matrix. |
| 22 | TL digest 09:30, Correction buttons feed DM view | GAP | Cadence captured (UJ-2, FR-28/30); "evening summary" in UJ-2 and FR-17 missing the lists FR-30 updates. See GAP 6. |
| 23 | Tech Leads add standing rules | CAPTURED | FR-33. |
| 24 | Signal routing matrix, 6 categories | CAPTURED | §8 (row 4 residue: GAP 1). |
| 25 | G-1/G-2/G-3 | CAPTURED | §8.1 G-2, G-3; G-1 rewritten per L41. |
| 26 | UJ-2: no money in digest, burn 1.5–2× | CAPTURED | UJ-2, matrix row 2, FR-28. |
| 27 | Row 6 "manually" = DM Send in Slack (assumption) | SUPERSEDED | By L31. |
| 28 | Technical sources and daily cadence are Vision | GAP | §6.3 lists them, but matrix row 1, FR-28, UJ-2 still treat telemetry as MVP. See GAP 5. |
| 29 | TL changes to DM view need DM confirmation | CAPTURED | FR-31, FR-33, UJ-2, Glossary Correction. |
| 30 | MVP slice of UJ-2 to define (assumption) | SUPERSEDED | Resolved by L56 (F5 Should) and L103 (digest after Weekly Run); residue in GAP 5. |
| 31 | Copilot never sends; DM sends; email+PDF Vision | CAPTURED | §5, UJ-1 climax, matrix row 6, FR-27, FR-38, §6.3. |
| 32 | Pack output format (assumption) | SUPERSEDED | By L89 (.pptx). |
| 33 | UJ-3 hiring manager | CAPTURED | UJ-3. |
| 34 | UJ-3/4/5 captured | SET-ASIDE-OK | Event. |
| 35 | Op-model note and video toward MVP (assumption) | SUPERSEDED | By L56 (F9, F10 Must). |
| 36 | Portfolio-surface needs from UJ-3..5 | GAP | Mostly in FR-55/63/65/66/68; golden-set seeding documentation missing. See GAP 8. |
| 37 | Journeys complete | SET-ASIDE-OK | Event. |
| 38 | No real career figures in repo | CAPTURED | FR-68, FR-58, F9 description, UJ-5 climax. |
| 39 | Vision drafted | CAPTURED | §1 (several-teams part removed per L47/L141). |
| 40 | Usefulness research done | SET-ASIDE-OK | Research note; digest file referenced in §0. |
| 41 | P1: work items, not people | CAPTURED | G-1, matrix row 2, FR-11, UJ-2. |
| 42 | P2: visible overrides, counter-metric | CAPTURED | G-4, FR-25, SM-C1. |
| 43 | P3: automated checks first, error log, meeting hygiene | CAPTURED | G-5, FR-45, FR-61. |
| 44 | P4: provisional thresholds, calibrated judge, seeded errors | CAPTURED | FR-50, FR-51, FR-3, FR-49, addendum free checks. |
| 45 | P5: author measures own baseline | CAPTURED | FR-59, Open Q6. |
| 46 | P6: only critical alerts; rest in digest | CAPTURED | G-6, FR-28, FR-29. |
| 47 | P7: several-teams removed from Vision | CAPTURED | Absent from §1 (strengthened by L141). |
| 48 | Business-case research done | SET-ASIDE-OK | Research note. |
| 49 | Value framing: margin first | CAPTURED | §1 para 3, FR-58, §7 business outcome. |
| 50 | Lived-experience paragraph | CAPTURED | §1 para 3, labelled not measured. |
| 51 | Pulse survey before/after | CAPTURED | FR-60. |
| 52 | Glossary drafted; "Correction" | CAPTURED | §3 (naming question closed by L53). |
| 53 | "Tech Lead" for all leads | CAPTURED | §3; no "Team Lead" left. |
| 54 | Glossary: Risk, Assumption, Escalation | CAPTURED | §3. |
| 55 | Glossary: Issue, Dependency, RAID | CAPTURED | §3. |
| 56 | MVP scope Must/Should/Vision | CAPTURED | §6.1–6.3 (Slack-review part superseded by L74/L81). |
| 57 | Cover message stays in MVP (assumption) | SUPERSEDED | By L64. |
| 58 | Must exceeds 20 h (assumption) | SUPERSEDED | By L59/L60. |
| 59 | Extend budget, figure pending | SUPERSEDED | By L60. |
| 60 | Budget 60 h | CAPTURED | §6 header (estimate superseded by L135). |
| 61 | Real-tool goal; NFR-1..7 | CAPTURED | §9.1. |
| 62 | addendum.md created | SET-ASIDE-OK | Event; addendum exists. |
| 63 | NFR-7 scale target (assumption) | SUPERSEDED | By L66. |
| 64 | Cover message confirmed in MVP | CAPTURED | FR-21, UJ-1 climax. |
| 65 | NFR-8 messenger-independent | CAPTURED | NFR-8 (reworded per L81), addendum. |
| 66 | NFR-7 confirmed | CAPTURED | NFR-7. |
| 67 | FRs written by walking features | SET-ASIDE-OK | Process. |
| 68 | F1: 10 snapshots, seed, detection week | CAPTURED | FR-1, FR-6. |
| 69 | F1: storylines plus data defects | GAP | Seeded in FR-2/FR-3/FR-6, but FR-11 detection list mismatches. See GAP 7. |
| 70 | F1 financials | CAPTURED | FR-4. |
| 71 | FR-1..8 drafted | SET-ASIDE-OK | Event. |
| 72 | Golden set = one continuous 10-week Program | CAPTURED | FR-1, FR-49, FR-50. |
| 73 | Regulatory Watch idea | SET-ASIDE-OK | Out of PRD; IDEA-1 in ideas-backlog.md (verified). |
| 74 | CLI trigger and CLI review; n8n Vision/stretch | CAPTURED | FR-9, FR-10, F4, §6.0, §6.3. |
| 75 | Risk rubric, any-5 rule | CAPTURED | FR-12 (matrix supplied in L87). |
| 76 | Finance Analyst metrics, EVM primary | CAPTURED | FR-13, FR-14, FR-15. |
| 77 | Scope-creep signal sources | CAPTURED | FR-16, FR-3. |
| 78 | Run time 5–15 min | CAPTURED | FR-9, UJ-1, SM-C4. |
| 79 | Dashboard placement (assumption) | SUPERSEDED | By L82. |
| 80 | Morning Brief is Vision | CAPTURED | §6.3. |
| 81 | Slack only for TL; F4 in CLI; NFR-8 reworded | GAP | PRD captured (F4, NFR-8, UJ-1, FR-65); addendum messaging adapter still lists review/approvals. See GAP 4. |
| 82 | Static HTML Run Report | CAPTURED | FR-17, Glossary, matrix rows 3 and 5. |
| 83 | Scope Analyst added | CAPTURED | F2 description, FR-12, FR-16. |
| 84 | FR-9..17, Earned Schedule, 0/100 | CAPTURED | FR-14 (with [ASSUMPTION]); UJ-1 risk updated again by L88. |
| 85 | F1 extended for F2 | CAPTURED | FR-2, FR-3, FR-4. |
| 86 | Budget at risk (assumption) | SUPERSEDED | By L135/L136. |
| 87 | 5×5 matrix bands, Critical → Escalation | CAPTURED | FR-12. |
| 88 | Matrix colour normalisation; UJ-1 Critical | CAPTURED | FR-12 table, UJ-1 step 4, Glossary Risk Score. |
| 89 | SteerCo Pack .pptx, guideline structure | CAPTURED | FR-18, FR-19, UJ-1 climax. |
| 90 | G-7; client budget slide contract-level | CAPTURED | G-7, Glossary Stakeholder (WSR part superseded by L95). |
| 91 | Citations to speaker notes when final | CAPTURED | FR-20. |
| 92 | English; tone by audience | CAPTURED | FR-22 (as amended by L95). |
| 93 | F3 written; open points | CAPTURED | FR-18–22; opens resolved by L94/L95. |
| 94 | Send copy without Citations | CAPTURED | FR-20, FR-27. |
| 95 | Weekly Status Report merged into Run Report | GAP | FR-17, FR-22, Glossary, UJ-1, row 5, G-7 updated; matrix row 4 still says "Weekly DM report". See GAP 1. |
| 96 | Budget re-estimate deferred | SET-ASIDE-OK | Process. |
| 97 | F4 edits by conversation and file | CAPTURED | F4, FR-23, FR-24, FR-25. |
| 98 | Four overridable items | GAP | FR-25 has four; Glossary Override and G-4 still two. See GAP 2. |
| 99 | Version history and edit log | CAPTURED | FR-26. |
| 100 | Readiness checks before final | CAPTURED | FR-27. |
| 101 | F4 written | CAPTURED | FR-23–27. |
| 102 | Justified number mismatch logged | CAPTURED | FR-27. |
| 103 | Digest after each Weekly Run; rename to Tech Lead Digest | CAPTURED | FR-28, Glossary, UJ-2, §6.3. |
| 104 | Alert rule and 3-Alert cap to DM | CAPTURED | FR-29 ([ASSUMPTION] per Workstream); UJ-2 edge-case mismatch noted in GAP 5. |
| 105 | DM confirms Corrections in Slack | CAPTURED | FR-31. |
| 106 | Real Slack bot, scripted replies | CAPTURED | FR-32. |
| 107 | F5 written | CAPTURED | FR-28–32, §6.2, §6.3. |
| 108 | F6 adding rules | CAPTURED | FR-33. |
| 109 | Rules as context with eval case | CAPTURED | FR-34. |
| 110 | Rule lifecycle, quarterly review, conflicts | CAPTURED | FR-35. |
| 111 | Rule suggestion after 3 repeats; rules.md | CAPTURED | FR-36, FR-37. |
| 112 | F6 written | CAPTURED | FR-33–37. |
| 113 | All hooks in MVP | CAPTURED | FR-38–44. |
| 114 | Citation check two levels | CAPTURED | FR-39. |
| 115 | Max 2 revisions then unverified | CAPTURED | FR-40. |
| 116 | Critic agent kept | CAPTURED | FR-41. |
| 117 | Error Log sources | CAPTURED | FR-45. |
| 118 | F7 written; extra hooks research | CAPTURED | FR-38–45; research closed by L119. |
| 119 | Extra hooks FR-46..48; others not adopted | CAPTURED | FR-46, FR-47, FR-48, Open Q9. |
| 120 | Extra hooks +3–5 h (assumption) | SUPERSEDED | By L135 re-estimate. |
| 121 | Author labels 30–50 examples | CAPTURED | FR-51. |
| 122 | Free-tier judge from other family | CAPTURED | FR-51 note, Open Q4, §11. |
| 123 | Headline metric ≥ 6 of 8 | CAPTURED | FR-50, SM-1, SM-4. |
| 124 | 1-vs-3 run criteria | CAPTURED | FR-52. |
| 125 | Three eval layers, spend cap | CAPTURED | FR-53 (CI smoke deferred to Phase 2 per L136). |
| 126 | F8 written; cost correction | CAPTURED | FR-49–55 (cost figure was conversation-only). |
| 127 | Token-volume cost assumption | GAP | Not in §11 or addendum. See GAP 9. |
| 128 | Eval catalogue in addendum | CAPTURED | addendum.md "Eval catalogue". |
| 129 | G-8 numbers by code | CAPTURED | §8.1 G-8, F2, FR-10–16, FR-49, FR-51, FR-65 ADR, addendum "Scored by". |
| 130 | F9 operating-model note | CAPTURED | FR-56, FR-59, FR-63. |
| 131 | Pulse survey time question; audience | CAPTURED | FR-60 ([ASSUMPTION] on Tech Leads). |
| 132 | F9 written | CAPTURED | FR-56–62. |
| 133 | F10 videos, README, traces, ADRs, demo mode | CAPTURED | FR-63–67. |
| 134 | F10 written incl. secret scan | CAPTURED | FR-68. |
| 135 | Re-estimate 67–100 h vs 60 h | CAPTURED | §6 header, §11. |
| 136 | Phase 1 / Phase 2 split | GAP | §6.0 captured, but FR-67 and FR-49 (Phase 1) depend on F5/F6 (Phase 2). See GAP 3. |
| 137 | Author does not code; engineering guidelines | CAPTURED | §0, §6 header. |
| 138 | Phase 1 estimate kept, to check | CAPTURED | §6, Open Q8, §11. |
| 139 | README states code by Claude Code | CAPTURED | FR-68. |
| 140 | Non-Goals and Success Metrics drafted | CAPTURED | §5, §7. |
| 141 | "One DM leads several teams" dropped entirely | CAPTURED | Absent from prd.md and both research digests (grep verified). |
| 142 | Non-Goals and SMs accepted | SET-ASIDE-OK | Approval event. |
| 143 | Reorder to BMAD template | CAPTURED | §0–§11 structure; all § refs resolve. |
| 144 | New sections pending review | SET-ASIDE-OK | Process; review pending. |
