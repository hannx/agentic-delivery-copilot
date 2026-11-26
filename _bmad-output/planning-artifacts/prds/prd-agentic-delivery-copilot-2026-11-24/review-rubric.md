# PRD Quality Review: Agentic Delivery Copilot

- **PRD:** `prd.md` (status: draft, updated 2026-11-25) and `addendum.md`
- **Rubric:** `.claude/skills/bmad-prd/assets/prd-validation-checklist.md`
- **Reviewed:** 2026-11-25
- **Gate verdict:** Not yet safe to hand to architecture and epics/stories. Two critical findings and six high findings need one focused Update pass first. None needs a rethink; most are a sentence or a table row.

## Overall verdict

The PRD has a clear thesis: protect delivery margin by detecting problems early, with people deciding. It has strong guardrails (G-1 to G-8), a well-chosen headline metric (detection lead time, SM-1), and FRs that are mostly testable and unusually specific. It is better than most PRDs at this stage. Two structural problems would hurt the build:

1. The Signal Category routing matrix (§8), which every Signal, route and eval score depends on, does not cover several Signals the FRs create. Category 1 also relies on technical telemetry that §6.3 defers to Vision.
2. The §6.0 Phase 1 cut includes requirements that depend on Phase 2 features, so a story writer following §6.0 literally will hit stories that cannot be built.

A cluster of contradictions also needs resolving before the architecture is designed: who receives Slack messages, how Standing Rules execute, and what UJ-5 shows. Each one is easy to fix.

## Decision-readiness: adequate

Decisions are mostly stated as decisions, with the alternative given: "The DM's internal weekly report is the Run Report (FR-17)... no separate internal document is drafted" (§4.3), the 0/100 EV rule with an open question, and the judge from another model family with its reason. Trade-offs are named where it matters (§1: "Hours saved for the DM are a secondary benefit"; FR-46 gives its reason; G-1 to G-8 each have a "Why"). The ten Open Questions are genuinely open.

The weak spot is the budget decision in §6: "Must 57–85 h, Should +10–15 h, against a 60-hour budget." The PRD splits delivery into phases but never says whether the 60 h is still the cap, or whether Phase 2 is committed, optional or abandonable. Phase 1 (~55–60 h) contains almost all of Must, so the estimate probably assumes the low end of 57–85 h. There is one `[NOTE FOR PM]` in the whole document, and none sits at this tension, which is the biggest one.

### Findings
- **medium**: The budget and Phase 2 commitment are left unresolved (§6 intro, §6.0, Open Q 8). Must is estimated at 57–85 h against a 60 h budget, and Phase 1 removes only FR-24, FR-41, FR-48, part of FR-14, part of FR-53 and FR-64. That suggests ~55–60 h assumes the low end. *Fix:* state whether 60 h is a hard cap, what is cut if Phase 1 overruns (a ranked cut list), and whether Phase 2 is committed. Add a `[NOTE FOR PM]` here.
- **low**: Open Q 9 names hooks ("Standing Rule poisoning check, start-of-run config check, end-of-run completeness check") that appear nowhere else in the PRD (§10). *Fix:* describe them in one line each under F7 as deferred, or move them to the addendum.

## Substance over theater: strong

Very little here is furniture. The NFRs have product-specific tests (NFR-1, NFR-4, NFR-8). The guardrails cite evidence. The Vision paragraph is specific to delivery margin and this author. There are five personas, which is above the rubric's four, but each one drives distinct requirements. Camille drives FR-56/FR-58, Thomas drives FR-49/FR-65/FR-66, and Sophie drives FR-58/FR-59 and the synthetic-data label. That fits a portfolio product whose second audience is hiring managers.

### Findings
- **low**: §1 paragraph 3 ("In her experience the gain is also how the work feels... eases burnout") is persuasive but doesn't drive any FR. It is honestly labelled "not a measured claim". *Fix:* optional. Keep it, or move it to the operating-model note (F9), where it supports FR-60.

## Strategic coherence: strong

The thesis (margin leaks quietly, so early detection plus human decisions protects it) runs straight through: storylines with detection weeks (FR-6), SM-1 as the primary metric, four counter-metrics each naming what they counterbalance, and an honest "Business outcome (real Programs only, post-MVP)" line that claims nothing on synthetic data. The MVP scope kind (a problem-solving demonstrator plus a portfolio surface) matches the scope logic.

### Findings
- **low**: SM-7 (approved-without-edits rate, "author's own use") is measured by the author on synthetic packs she designed. That says little about adoption (§7). *Fix:* call SM-7 a mechanism check in the MVP (the metric pipeline works), not an adoption result. Or move it under "real Programs only".
- **low**: In Phase 1 there is no counter-metric against over-alerting, because SM-C2 depends on F5, which is Phase 2 (§7, §6.0). *Fix:* name SM-4 precision as SM-1's Phase 1 counterweight.

## Done-ness clarity: adequate

Most FRs have specific, checkable consequences, for example FR-12's banding table and any-5 rule, FR-20's "no Work Item ID, Speaker ID or Transcript quote anywhere, notes included", and FR-27's itemised checks. A few gaps remain in places where stories need numbers.

### Findings
- **medium**: Several thresholds are left unstated (FR-13, FR-39, FR-44, FR-51, SM-C4). FR-13 says "within a stated tolerance" but states none. FR-44 sets "a token and cost budget" with no value, and SM-C4 checks "within their caps" without one. FR-39 and FR-51 say the verifier or judge is used "only if agreement is acceptable", without defining acceptable. *Fix:* give a tolerance (e.g. ±0.01 currency units, or exact match with Decimal), a provisional per-run cost cap in currency (tagged `[ASSUMPTION]`, linked to Open Q 2), and a provisional agreement bar (e.g. Cohen's κ ≥ 0.6 or ≥ 80% agreement).
- **medium**: FR-1 asks for byte-identical regeneration, but Transcripts are probably LLM-written (FR-1, FR-3). "The same seed produces byte-identical data" cannot hold if the generator calls an LLM for Transcript text, and FR-3's natural-language phrases suggest it will. *Fix:* say the generator is deterministic code (templates plus seeded randomness), or that any LLM-authored text is generated once and committed as fixtures, with the seed covering only the deterministic parts.
- **low**: Two FRs state limits loosely (FR-9, FR-19, FR-27). FR-9 says "finishes in 5–15 minutes", so a 3-minute run would technically fail. FR-19 and FR-27 say "at most ~15 words", and a tilde can't be checked automatically. *Fix:* "≤ 15 minutes" and "≤ 15 words" (or a hard cap such as 18).
- **low**: FR-41 (Critic) only says "findings are attached" and gives no detection target, while addendum eval 10 expects seeded contradictions (FR-41; addendum eval 10). *Fix:* add a consequence such as "catches ≥ N of the seeded cross-section contradictions", and add those seeds to F1.
- **low**: FR-30 removes items from "the unowned-problems list in the Run Report", but FR-17 has no such list (FR-30, FR-17; also UJ-2's "Anya's evening summary"). *Fix:* add "unowned problems" to the FR-17 contents, or reword FR-30.

## Scope honesty: thin

The Non-Goals (§5) do real work, the Vision list is explicit, and all six inline `[ASSUMPTION]` tags are indexed. The problem is the Phase 1 / Phase 2 cut in §6.0. It was written per feature group, but the FRs cross-reference each other, so Phase 1 quietly depends on deferred work. §6.1 still lists FR-24, the Critic and FR-48 as "Must" while §6.0 defers them, so "Must" now means two different things.

### Findings
- **critical**: Phase 1 includes requirements that depend on Phase 2 features (§6.0 versus FR-67, FR-49, FR-34, FR-45, FR-25, FR-50/SM-1).
  - **FR-67 (demo mode, F10, Phase 1):** it replays "the Tech Lead's scripted replies (FR-32) and a quarterly rule review (FR-35)". FR-32 is F5 and FR-35 is F6, both Phase 2. UJ-2 cannot be replayed without Slack.
  - **FR-49 (golden set, F8, "Phase 1 in full"):** it must include "a case per Standing Rule (FR-34)". FR-34 is F6, which is Phase 2.
  - **FR-45 (Error Log, Phase 1):** "a Tech Lead reports misses from Slack". Slack is Phase 2.
  - **FR-25 (Phase 1):** it records Overrides "whether she does it in conversation or by editing the file", but file re-reading (FR-24) is Phase 2. What Phase 1 does when the DM hand-edits the .pptx is undefined, and FR-27's number check would then check a stale model.
  - **SM-1 / FR-50 (Phase 1 headline):** 2 of the 8 storylines (the client-caused delay and the 40M-row input error) are UJ-2 storylines whose detection and resolution run through Tech Lead Corrections and a Standing Rule.

  *Fix:* add a "Phase 1 cut-outs" line to each affected FR, or a table in §6.0 listing which consequences apply in Phase 1. For example: FR-67 in Phase 1 replays UJ-1 only; FR-49 has no Standing Rule cases until F6; FR-45 has no Slack reporting until F5; in Phase 1, manual .pptx edits are unsupported and the copilot warns if the file changed (detect by hash). Confirm whether SM-1's denominator is 8 storylines in both phases.
- **medium**: §6.1 "Must" contradicts §6.0's deferrals (§6.1 F4 and F7 entries). F4 says "conversational and manual .pptx edits" and F7 lists the "Critic agent". *Fix:* mark deferred FRs in §6.1 "(Phase 2)", or recast §6.1 as "Must for MVP complete" and §6.0 as "Phase 1 subset".
- **low**: The §9 `[NOTE FOR PM]` is stale (§9 Notes). It says the real-data obligations "belong in a post-MVP readiness checklist", but FR-62 already puts that checklist in the MVP. *Fix:* point the note to FR-62.
- **low**: UJ-3's edge case says the operating-model note is "Should, not Must" "in the brief", but F9 is Must here (UJ-3 Edge cases). *Fix:* drop the brief reference or note that the PRD promoted it.
- **low**: Several thresholds are not tagged `[ASSUMPTION]`: the 15% workstream burn, max 2 revisions (FR-40), 3 occurrences (FR-36), and 1.5× (FR-29). They read as confirmed. *Fix:* confirm them or tag them.

## Downstream usability: thin

IDs are contiguous (FR-1 to FR-68, UJ-1 to UJ-5, SM-1 to SM-8 and SM-C1 to SM-C4, G-1 to G-8, NFR-1 to NFR-8) and nearly all cross-references resolve. The glossary is good and explicitly forbids synonyms. Downstream use breaks in three places: the Signal Category spine, the data model F1 must generate, and a few glossary terms used in ways that conflict with their definitions.

### Findings
- **critical**: The Signal Category taxonomy does not cover the MVP's Signals, and category 1 depends on Vision data (§8 matrix; FR-11, FR-12, FR-29, FR-46, FR-6; §6.3; UJ-2). FR-11 says each Signal has "exactly one Signal Category", and routing, FR-48 and eval 2 ("correct Signal Category and therefore recipient") all depend on it. Yet:
  - Several Signals the FRs create have no matrix row: rule-detected data defects (FR-11), Assumption contradicted by evidence (FR-12), blocked Dependency on the critical path (FR-12), the injection report "as a Signal to the DM" (FR-46), unlinked contingency drawdown (FR-15), and Transcript-vs-Work Item contradictions (FR-3/FR-16).
  - FR-29 sends a Tech Lead an Alert for a critical-path "blocked Dependency". If that Signal falls under category 5 (Risk/RAG), it breaks FR-11's "categories 3–6 never go to a Tech Lead directly".
  - Category 1 ("Technical telemetry: failed overnight builds, ETL errors, API timeouts, PRs in review") needs the sources §6.3 lists as Vision ("Technical telemetry sources for Tech Leads (ETL runs, GitLab PRs, CI/CD, commits)"). F1 generates none of them (FR-2 to FR-5). UJ-2's digest content ("14 commits, 9 CI/CD reruns", stale PRs, ETL validation) and its edge-case Alert ("Migration throughput degraded 60%") therefore have no MVP data source. That Alert also fails FR-29's own Alert rule, which only allows Burn ≥ 1.5× or a blocked Dependency.

  *Fix:* extend the matrix, or add a mapping table "Signal type → Signal Category" covering every Signal-raising FR. Decide whether F1 generates a minimal synthetic telemetry feed (ETL batch row counts, PR ages), which would move it from Vision into F1. Otherwise, rewrite category 1 and the UJ-2 MVP path around Work Item data only. Align FR-29's Alert rule with the UJ-2 edge case.
- **high**: F1 does not generate data that later FRs depend on (FR-2 to FR-6 versus FR-10, FR-29, FR-6, UJ-1). The gaps are:
  - **Critical path:** FR-29 and FR-12 use it, but it is neither generated nor defined, so it's unclear whether code computes it from Dependencies or reads it as a flag.
  - **Master Data readiness** ("6 of 14 critical tables", a FR-6 storyline): no table-level cleansing data exists.
  - **SKUs, Item Master and UAT scenarios:** the FR-10 Follow-up Run and addendum eval 11 need "SKU list vs answer key".
  - **Migration batch row counts and baseline:** the FR-6 40M-row storyline and the UJ-2 Standing Rule need them.
  - **Milestones with baseline dates:** FR-19 and Earned Schedule need them, and FR-4 only mentions milestone penalties.

  *Fix:* add an FR (or extend FR-2/FR-4) listing every entity the generator produces, and add Critical Path and Milestone to the glossary with a rule for how the critical path is determined.
- **high**: The Slack-to-DM channel contradicts itself (FR-29, FR-31, FR-33, FR-35 versus FR-65, §6.2, NFR-8). FR-29 sends capped Alerts "to the DM as one Slack message". FR-31 and FR-33 have the DM confirm in Slack, and FR-35 notifies her in Slack. But FR-65's ADR is "DM review in the CLI with Slack only for Tech Leads", and §6.2 says "Slack is used only here" (meaning F5). NFR-8 says DM review "does not depend on a messenger", while FR-38 lists "Slack to Tech Leads and the DM". *Fix:* pick one rule. A likely version: "the DM reviews Drafts in the CLI and receives Slack only for confirmations and capped Alerts (F5)." Retitle the ADR to match.
- **medium**: The glossary drifts from usage on key terms.
  - **Override** (§3) covers "a RAG Status or Risk Score", but FR-25 defines four Override types (adding Signal dismissal and CR Candidate accept/reject). G-4 and SM-C1 say "status or score".
  - **Draft** covers "any copilot output before... finalised", yet "Draft or Run Report" is used as if they were disjoint (FR-11, G-8, SM-2). NFR-4 puts the data-gap notice "in the Draft", while FR-17 puts it in the Run Report.
  - **Correction** applies only to Alerts, so a Tech Lead can't push back on Tech Lead Digest Signals, despite the JTBD "push back when a signal is wrong" (§2.1).

  *Fix:* update the Override definition. State whether the Run Report is a Draft and use one phrasing. Point NFR-4 at the Run Report. Say whether digest items accept Corrections.
- **medium**: Terms that stories will need are missing from the glossary: send copy (FR-20, FR-27, SM-3), answer key, storyline, detection week, critical path, Milestone, source interface, routing matrix, data-gap notice, open-items list, Earned Schedule, Critic, and Risk/Finance/Scope Analyst. *Fix:* add them to §3. Developers will name code after them (CLAUDE.md: "Use its glossary terms in code").
- **medium**: Matrix recipients conflict with the user definitions (§8 rows 1 and 6; §2.2; §3 Stakeholder; UJ-1). Row 1's recipient is "Tech Lead and developers", but §2.2 says developers are not users. Row 6 lists "Client Sponsor, CFO, client PM", while the glossary Stakeholder and UJ-1 include the integrator's Account and Delivery Directors and the Supply Chain Director. Row 4's channel, "Weekly DM report before SteerCo", is a synonym for the Run Report. *Fix:* row 1 becomes "Tech Lead", row 6 becomes "Stakeholders (via DM)", and row 4 becomes "Run Report".
- **medium**: The Category 2 range does not match the Alert threshold (§8 row 2, FR-29, NFR-3, UJ-2 step 2). The matrix says "1.5–2×", FR-29 says "at least 1.5×", and UJ-2 says "1.5–2× over its hour estimate" (which could be read as 2.5–3×). Nothing says what happens above 2×. *Fix:* state the band explicitly. For example, ≥ 1.5× is category 2, and ≥ 2× on the critical path also triggers an Alert.
- **medium**: The addendum's eval plan contradicts FR-53 (addendum "Smoke eval in CI" and "Cost levers" 2; FR-53, FR-50). The smoke eval "covers evals 1, 4, 5 and 7" on one snapshot, but eval 1 (detection lead time) compares first-raised week with detection week and needs consecutive weeks. Cost lever 2, "Full eval on the 5 key weeks", contradicts FR-53's "all 10 weekly snapshots". *Fix:* remove eval 1 from the smoke eval. Either allow the 5-week option in FR-53 as a stated cost fallback or drop the lever.
- **low**: Casing drifts in §8 and UJ text ("work item", "speaker ID", "alert", "SteerCo pack", "error log", "Program" vs "project"). *Fix:* normalise to glossary case. §8 is the section most likely to be extracted on its own.
- **low**: The addendum uses "Reporter", which is not a PRD term (addendum, Architecture notes). *Fix:* "the Run Report writer", or add the term.

## Shape fit: adequate

The PRD has two audiences: an in-product operator (DM and Tech Lead) and a portfolio reader (hiring managers). It handles them with two clearly separated UJ groups, which is the right shape. The weak spot is that many FRs specify implementation rather than capability. For a portfolio piece some of that is deliberate, because the technology choice is part of what's being proven. But mixing it into capability FRs blurs what architecture may decide. In one place (FR-34) it contradicts a guardrail.

### Findings
- **high**: Standing Rules as prompt instructions contradict G-8 and FR-39 (FR-34, G-8, FR-39, UJ-1/UJ-2 edge cases). FR-34 says "Standing Rules are applied as instructions in the agents' context". The two showcase rules are deterministic checks: the UJ-2 rule compares a row count against a baseline, which G-8 says must be code, and the UJ-1 rule checks attribution against Speaker ID. FR-39 already checks the UJ-1 rule word for word on every run. So FR-34's consequence, "an eval case that fails when the rule is removed", cannot fail for the attribution rule. *Fix:* restate FR-34 as a capability ("a confirmed Standing Rule changes later runs' output"). Let architecture decide between a prompt instruction and a parameterised code check (G-8 suggests code for checkable rules). Replace the attribution example with one FR-39 doesn't already cover (e.g. "treat utterances by the client PM about dates as commitments only if confirmed in a Work Item"), or have the rule tighten FR-39 for a known-confused speaker pair (G-5).
- **high**: UJ-5 shows margin in the SteerCo Pack, which breaks G-7 (UJ-5 Path 2 and Climax; G-7; FR-17). Sophie "watches... the SteerCo pack the agent assembled, its structure, margin against plan", and the climax is "the Finance Analyst forecasting margin against plan". G-7 forbids margin in the SteerCo Pack, and Margin vs Plan appears only in the Run Report. A demo built to UJ-5 would either break G-7 or show something else. *Fix:* rewrite UJ-5 so Sophie sees the Run Report for margin and the SteerCo Pack for structure and client-safe framing. That contrast is itself a good interview moment.
- **medium**: Implementation choices are scattered through capability FRs: MCP (FR-8), python-pptx (FR-18), `rules.md` (FR-37), GitHub Actions (FR-53), Langfuse (FR-54, FR-66), Mistral (FR-51), the orchestrator plus three analyst agents (§4.2), and the Critic "agent" (FR-41). *Fix:* add a short "Fixed technology decisions" subsection (e.g. §8.2 or §9.2) that lists them as constraints with a one-line reason each (portfolio proof, ADRs in FR-65). Then word the FRs as capabilities that reference it. Architecture then knows what is fixed and what is open.
- **low**: The SteerCo guideline and template are external and unresolved (FR-18, FR-19, Open Q 10). FR-19 cites "the author's SteerCo guideline", which isn't in the repository, and the template designer is an open question, but FR-18 is Phase 1. *Fix:* state that FR-19's consequences are the complete testable subset of the guideline, and resolve Open Q 10 before the F3 stories.

## Mechanical notes

- **ID continuity:** FR-1 to FR-68, UJ-1 to UJ-5, SM-1 to SM-8, SM-C1 to SM-C4, G-1 to G-8 and NFR-1 to NFR-8 are all contiguous and unique. The FR numbers cited inside the addendum resolve.
- **Cross-references:** all resolve, with these exceptions:
  - FR-14 cites G-4 for the optimism of self-reported percent complete. G-4 is about visible Overrides; the link is only thematic. Consider removing it.
  - FR-30's "unowned-problems list" has no target in FR-17.
  - FR-51's "§9 note on real client data" resolves but now duplicates FR-62.
- **FR-20 formatting:** the send-copy bullets sit after a blank line inside Consequences and read as an orphan list. The send copy is also a separate capability. Consider making it its own FR, or a clearly labelled sub-block.
- **Assumptions Index roundtrip:** clean. All six inline `[ASSUMPTION]` tags (FR-14, FR-29, FR-51, FR-57, FR-60, §6) are indexed, and every index entry appears inline. Untagged thresholds are listed under Scope honesty.
- **UJ protagonists:** all five are named, with context carried inline. UJ-1 step 4, "in the demo, Anya's reply is simulated", probably means her question or the follow-up input. Clarify it.
- **FR-6 vs FR-50:** FR-6 says "at least these" 8 storylines, while FR-50 and SM-1 use a fixed "6 of 8". If storylines are added, the target should become a ratio (≥ 75%).
- **NFR-1, NFR-2 and FR-8 tests:** these need a second source implementation, and the MVP has only one. Say explicitly that a minimal fake source in tests satisfies them.
- **NFR-7:** it has no test. F1 does not say whether the synthetic Program reaches "a few thousand Work Items". Add volumes to F1, or add a scale test.
- **Required sections:** all are present for the stakes and product type.

## Finding counts

| Severity | Count |
|---|---|
| Critical | 2 |
| High | 4 |
| Medium | 10 |
| Low | 13 |

Mechanical notes are not counted as findings.
