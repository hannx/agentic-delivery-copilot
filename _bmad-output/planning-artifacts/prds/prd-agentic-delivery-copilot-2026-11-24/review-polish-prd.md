# Polish log: prd.md (bmad-review, lenses structure + prose)

Date: 2026-11-25. Backup before edits: `/private/tmp/claude-501/-Users-hanna-Coding/3ccebab1-0936-42f4-9e94-6c4ec968c4e8/scratchpad/prd.before-polish.md`.

Read: the PRD exists to give the author and downstream BMAD workflows (architecture, stories, Claude Code) a testable, glossary-anchored MVP spec. Structure model: requirements/reference document. Overall shape (sections 0–11, features → FRs → testable consequences) fits that purpose. No sections cut, moved or merged.

Checked after the edits: frontmatter, headings, every FR/UJ/SM/G/NFR ID, every number and every `[ASSUMPTION]` / `[NOTE FOR PM]` tag are identical to the backup.

## Applied (48 edits)

**Structure**
- §0: merged two consecutive sentences that both pointed to `addendum.md` into one.
- §11 Assumptions Index: moved the FR-44 entry into document order (it was listed after §6). No entries added or removed.
- §6.1 / §6.2: bold labels now put the colon inside the bold (`**F1. Synthetic Program Data:**`), matching §2.1.
- Removed a stray double blank line after FR-27.
- File names in §8.1 G-1 and §9 notes put in backticks, matching §0.

**Prose: glossary terms used exactly as defined in §3** (the PRD says it uses them "without synonyms"; these places used lowercase or variant forms)
- §1 Vision: Program, Work Item(s), Transcripts, RAG Status, Stakeholders.
- UJ-1: SteerCo Pack (title), Workstreams (2), Work Items, Stakeholders.
- UJ-2: Work Items (3), Estimate (for "hour estimate").
- UJ-5: SteerCo Pack.
- §8 intro: Signal, Signal Category.
- §8 routing table: Alert (3), Work Item (3), Estimate, Workstream, Scope Creep, Risk Scores, RAG Statuses, Override, SteerCo Pack, Stakeholders.
- §8.1: G-1 Signals, Work Items, Workstreams; G-3 Speaker ID, Work Item; G-4 Overrides; G-5 Speaker ID, Draft, Citation, the Error Log; G-6 Alerts; G-8 SteerCo Pack.
- §9: Workstream (NFR-3), Tech Lead Digests (NFR-8), Signal (`[NOTE FOR PM]`).

**Prose: clarity**
- UJ-1 step 4: untangled "asks a follow-up question, which 20% of SKUs ..., based on tracker history, which the copilot answers" into a single clear clause.
- UJ-2 entry state: "everything non-critical: non-critical slips" became "everything non-critical: slips".
- UJ-2 step 1: removed the second "not money" (it repeated the previous sentence).
- §1 Vision: removed the double colon in one sentence ("business outcomes (revenue, adoption, user satisfaction)").
- G-4: "vs." became "vs", the form used everywhere else.

## Found but deliberately not changed (author's decision)

1. **`[NOTE FOR PM]` in §9 vs FR-62.** The note says the real-data obligations "belong in a post-MVP readiness checklist", but FR-62 already puts that checklist into the MVP operating-model note. Decide whether to cross-reference FR-62 or reword the note.
2. **UJ-3 edge case** says the operating-model note "is Should, not Must" (in the brief). In the PRD, F9 is Must (§4.9, §6.1). Decide whether to mark the line as historical or drop the parenthesis.
3. **NFR-4** says "the Draft states which sources were missing", but the data-gap notice lives in the Run Report (FR-17, FR-44), and the glossary does not clearly make the Run Report a Draft. Decide whether NFR-4 should say "the Run Report and any Draft".
4. **§8 row 6 recipients** ("Client Sponsor, CFO, client PM") list fewer people than the glossary's Stakeholder (which also includes the integrator's account and delivery directors) and UJ-1's recipient list. Decide whether to align them.
5. **"burn" vs "Burn".** The glossary defines Burn as hours, but most of the text uses lowercase "burn", often meaning burn against a money budget (FR-13, §8 row 3, NFR-3). Capitalising everywhere could change the meaning, so the text is left as it is. Decide whether "burn vs budget" is Burn or a separate concept.
6. **§8 row 6 "declining change requests"** and **row 4 "draft Change Request register"**: unclear whether these mean the glossary CR / CR Candidates or generic client requests. Left as they are.
7. **FR numbering out of sequence** (FR-72 in F1, FR-73 in F2, FR-69 in F8). Left as it is because renumbering is out of scope. Noted for readers.
8. **§1 Vision, third paragraph** (~250 words) mixes the business rationale with the author's personal motivation. A structure pass could split it into two paragraphs, but it was left whole because the wording is the author's voice and the content is out of scope for this polish.
