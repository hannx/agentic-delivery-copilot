---
review: adversarial
target: ARCHITECTURE-SPINE.md (draft, 2026-11-25)
lens: "Construct two units one level down (F1–F10 stories, built by Claude Code sessions that do not see each other) that each obey every AD to the letter yet still build incompatibly. Every pair is a hole to close with a new or tightened AD."
sources_read: ARCHITECTURE-SPINE.md, .memlog.md, prd.md (§3–§11), addendum.md (connector notes), docs/engineering-guidelines.md
date: 2026-11-25
verdict: NOT YET A SAFE BUILD SUBSTRATE — the paradigm and the ownership intent are right, but the spine names its shared artifacts (Fact Registry, Signal key, run folder, StatePort, Error Log, config) without fixing their shapes, owners or lifecycles. Stories built in isolation will diverge on all of them.
counts: {pairs: 23, critical: 5, high: 12, medium: 6, tightened_ADs: 9, new_ADs: 5}
---

# Adversarial review: incompatible-but-compliant unit pairs

## Verdict

The spine is right about *what* must be shared (one key function, one registry, one port, one check type) but mostly silent on *the shape, the owner and the lifecycle* of each shared thing. "Schema grows story by story" (Deferred) plus "agents reference fact IDs" plus "one folder per run" is exactly the combination that lets two Claude Code sessions each comply and still disagree. Five pairs break the Phase 1 demo outright (critical); twelve more break a Must FR or an eval metric (high).

Close the holes with 9 tightened ADs (AD-1, 3, 4, 5, 6, 7, 8, 11, 13) and 5 new ones (AD-14 Run lifecycle and folder contract, AD-15 Effective state, AD-16 Shared source contract, AD-17 Error Log and check taxonomy, AD-18 Inbound actions). A consolidated list of the proposed AD text is at the end.

Severity: **critical** = breaks the Phase 1 end-to-end demo or the headline metric (SM-1); **high** = breaks a Must FR or a reported metric; **medium** = drift, rework or a Phase 2 trap.

---

## A. Signal identity (AD-6)

### H1 (critical). Week N analyst vs week N+1 analyst: the key moves when the storyline grows

- **Unit A:** F2 Risk Analyst story, week 3. Bank Gateway overrun cites `INT-402` and Workstream `WS-2`. Key = `(5, {INT-402, WS-2})`.
- **Unit B:** the same story, week 5. The storyline has grown (FR-6 "start, grow and resolve"); the LLM now cites `INT-402, INT-417, WS-2`, or drops `WS-2`. Key = `(5, {INT-402, INT-417, WS-2})`.
- **Why every AD permits it:** AD-6 defines the anchor set as "the sorted IDs ... from the references the agent supplied". Both runs supply references; code computes the key; agents assign no IDs. Nothing says *which* references are anchors or that they must be stable.
- **What breaks:** the week-3 Signal shows as *closed* and a *new* one opens (FR-73); the DM's week-3 Override does not carry over (FR-25, FR-73); detection lead time (FR-50, SM-1) restarts at week 5. An LLM choosing slightly different supporting citations each week is the normal case, not an edge case.
- **AD fix (tighten AD-6):** separate *subject* from *evidence*. A Signal has a `subject` (one or more typed entity refs that say what the Signal is *about*) and `citations` (evidence). The key is computed from `subject` only. Continuity across weeks is explicit: the application passes each analyst last week's open Signals with their keys; the analyst may set `continues: <key>` choosing only from that list; code validates the choice (same category family, subject overlap ≥ 1) and keeps the original key. A key changes only when code mints a new Signal.

### H2 (critical). F2 history diff vs F8 matcher: equality vs overlap

- **Unit A:** F2 history story uses AD-6's key function with equality: same key last week = ongoing.
- **Unit B:** F8 matcher story (built first, FR-69) implements the PRD rule: match if *at least one* Work Item or utterance ID in common, a *compatible* category, and week ≤ run week. To obey AD-6 ("one domain function ... used for ... the eval matcher") it calls the key function and compares keys for equality, or it writes its own overlap function and claims AD-6 compliance because it "uses" the key's anchor extraction.
- **Why every AD permits it:** AD-6 says one function is used by both, but identity (equality of keys) and matching (overlap, category compatibility, utterance IDs) are different operations. FR-69 also matches on *Transcript utterance IDs*, which are not in AD-6's anchor types at all.
- **What breaks:** either the matcher is stricter than FR-69 (eval undercounts, SM-1 fails for reasons unrelated to quality) or there are two anchor extractors that disagree about what a Signal refers to.
- **AD fix (tighten AD-6):** the domain owns three named functions in one module: `subject_refs(signal)` (single extraction), `signal_key(signal)` (identity, equality only), `matches(signal, answer_entry)` (FR-69 overlap rule, built on `subject_refs` plus citation utterance IDs). The matcher must not compare keys. Category compatibility is a table in the same module.

### H3 (high). Scope Analyst vs injection detector: empty anchor sets collide

- **Unit A:** F2 Scope Analyst raises three Transcript-only Scope Creep Signals ("5 years of history", "quick fix", "that was implied"). They cite utterances only; no Work Item, Workstream, Milestone, Assumption or Dependency. Key = `(4, ∅)` for all three.
- **Unit B:** F7 injection story raises category 7 Signals for each seeded injection, also utterance-only: `(7, ∅)` for all.
- **Why every AD permits it:** AD-6's anchor types exclude utterances, Risks, Issues, CR Candidates, Master Data tables, SKUs and contingency drawdowns. An empty set is still a sorted set.
- **What breaks:** the cross-analyst merge collapses distinct Signals into one; FR-16 per-source-type counts and SM-5 are wrong; one Override dismisses all of them.
- **AD fix (tighten AD-6):** enumerate subject entity types to cover everything the PRD makes a Signal about: Work Item, Workstream, Milestone, Assumption, Dependency, Master Data table, SKU, contingency drawdown, Transcript utterance. An empty subject is a validation error at the boundary (AD-8). For utterance-anchored Signals the subject is the earliest cited utterance ID, and week-to-week continuity uses `continues` (H1).

### H4 (high). F2 merge vs F7 revise loop: merged Signals lose their author

- **Unit A:** F2 merge story: two analysts produce the same key; merge keeps the first narrative, unions citations, and returns one `Signal` with no analyst field (AD-6 only says "merged by code on the same key").
- **Unit B:** F7 revise-loop story (AD-7: the pipeline owns it; FR-40: the Claim "goes back to the agent that wrote it").
- **Why every AD permits it:** AD-1 orders merge before the gate; AD-6 says merge by key; neither says what survives a merge.
- **What breaks:** the gate fails a merged Claim and cannot tell which analyst to send it back to; the trace (FR-40, UJ-4) cannot show "this check sent this Claim back to this agent". A second variant: Risk says level Elevated, Finance says High for the same key; the merge keeps whichever ran first, so output depends on parallel completion order (violates AD-10's reproducibility goal).
- **AD fix (tighten AD-1):** merge is a pure domain function with a fixed rule: union citations; keep `provenance: list[(analyst_role, claim_ids)]` at Claim level; conflicting level/category → keep the more severe and record the disagreement; ordering by analyst role, never by completion time. Revisions go to the analyst named in the failing Claim's provenance.

---

## B. Numbers, facts and rendering (AD-5)

### H5 (critical). F3 pack writer vs F7 verification gate: the writer is not in the pipeline

- **Unit A:** F3 story adds the SteerCo Pack writer (AD-9 names it, on Opus) *after* the gate, right before render, because AD-1's step list is "merge → verification gate → render" and the writer has to see verified Signals.
- **Unit B:** F7 gate story checks the assembled *Signals* (AD-7 "assembled output") and passes.
- **Why every AD permits it:** AD-1's fixed step list has no writer step, no Critic (Phase 2), no cover message, no code post-processing (Risk Score banding, rule-based defect Signals, Alert classification). Each story inserts its step where it likes. The Follow-up Run (orchestrator) and the F4 conversational edit agent are also outside "the pipeline", so the gate and revise loop, owned by "the pipeline" (AD-7), do not cover them.
- **What breaks:** pack Claims, cover message and Follow-up answers reach the DM without Citation, Speaker ID, client-safe or number checks. That is the UJ-1 misattribution demo (G-3, G-5, G-7, SM-3, SM-6) failing in its main artifact.
- **AD fix (tighten AD-1, AD-7):** AD-1 lists every Weekly Run step in order: load → compute facts → analysts → code post-processing (scoring, rule-based defects, routing) → merge → history diff and carried state → pack writer and cover message → verification gate over Signals, pack and cover message → revise (max 2) → render. AD-7: the gate and revise loop are one application service `verify_and_revise(draft, author_role)` that *every* LLM-produced Draft goes through: Weekly Run, Follow-up Run, F4 conversational edits, Critic fixes.

### H6 (critical). Analyst output schema vs renderer substitution syntax

- **Unit A:** F2 analyst story: `Signal.summary` is a string with inline tokens, `"Burn is {{margin_vs_plan.program}} over plan"`. Agents reference fact IDs, as AD-5 requires.
- **Unit B:** F3 pptx renderer story: expects `Signal.fact_refs: list[str]` next to numeral-free prose, and inserts values into a template slot. The F2 HTML renderer passes `summary` through Jinja2, which evaluates `{{ ... }}`, so a Transcript line containing `{{` becomes template input (FR-46 goal hijack via the renderer).
- **Why every AD permits it:** AD-5 says agents "reference fact IDs in structured output" and "renderers alone substitute", but not *how* a reference sits in text. FR-19 placeholders (`[€__]`, `[Owner]`) and a bracket token syntax would also collide in the placeholder check.
- **What breaks:** each renderer parses a different syntax; numbers disappear or show raw IDs; the placeholder check (FR-27) blocks valid fact references or misses real placeholders.
- **AD fix (tighten AD-5):** prose is never a string with tokens. Every LLM text field is a list of typed segments defined in `domain`: `Text`, `FactRef(fact_id)`, `CitationRef(citation)`, `Quote(utterance_id)`, `Placeholder(kind)`, `DMValue(value, unit, justification_id)`. Renderers walk segments; agent text is passed to templates as data with autoescape and is never compiled as a template.

### H7 (high). Quote check vs "agents never write numerals"

- **Unit A:** F2 schema validator story enforces AD-5 literally: reject any digit in agent text.
- **Unit B:** F7 quote-check story (FR-39) requires quotes word-for-word: "of course you'll migrate 5 years of history, not 2". Also IDs (`INT-402`), "Phase 2", "slide 4", dates. And F4: the DM says "set the budget line to €1.2M, agreed with the client"; the edit agent must write that number (FR-27 justified mismatch).
- **Why every AD permits it:** AD-5 forbids numerals without saying where; AD-7 requires verbatim quote matching; F4 needs DM-supplied numbers. All three can be obeyed by different stories only by contradicting one another.
- **What breaks:** either quotes are paraphrased (the misattribution check cannot match, SM-6) or the validator is weakened ad hoc in each story.
- **AD fix (tighten AD-5, uses H6 segments):** the numeral ban applies only to `Text` segments, and the number check (not a regex ban) is the enforcement. Quotes are `Quote(utterance_id)`: the agent supplies the ID and code inserts the verbatim text and Speaker ID, so quotes are correct by construction. DM-supplied numbers are `DMValue` and are logged as justified mismatches (FR-27). IDs live in `CitationRef`, dates in facts.

### H8 (high). F2 compute vs F3 renderer and F7 client-safe check: no fact catalog

- **Unit A:** F2 Finance compute story registers `margin_vs_plan.program`, `burn.ws_data_migration` (slug from the Workstream *name*, as in the spine's example), `cpi.program` with value `0.92`, and `burn_over_budget.ws_data_migration` with value `15.0`, unit `"%"`.
- **Unit B:** F3 template story hard-codes `margin.program`, formats any `pct` unit as ×100 ("1500%"), rounds money to thousands. F7 client-safe check (FR-42: "any number equal to an internal value, to rounding") rounds to two decimals.
- **Why every AD permits it:** AD-5 gives facts "stable ID, value, unit, source references"; the convention table gives one example ID format. There is no catalog of metric names, no unit vocabulary, no "internal financial" flag, and no single formatter (AD-5 says renderers format; two renderers each format). Slugs built from names differ on the held-out seed (FR-1 "different names"), so a template that names `ws_data_migration` works on one seed only and arguably violates AD-12.
- **What breaks:** missing numbers in the pack, wrong percentages, the client-safe check missing a leaked margin rounded differently (SM-3), and the held-out-seed eval (SM-1) failing on rendering.
- **AD fix (tighten AD-5):** one `domain.facts.catalog` module is the only place metric names are declared, each with `kind` (money, ratio stored as a fraction, count, duration_days, date, score), `scope` (program / workstream / work_item / milestone), and `internal_financial: bool` (FR-42 list). Fact IDs are `<metric>.<scope>.<source_id_lowercased>` built from source IDs, never names. One `format_fact(fact, audience)` function does all rounding and formatting; renderers, the number check and the client-safe check all call it.

### H9 (high). Post-analyst facts and Follow-up facts vs a registry built "at the compute step"

- **Unit A:** F2 Risk story: code computes Risk Score and level from the analyst's likelihood and impact (FR-12) *after* the analysts run, and stores them as plain ints on `RiskAssessment`. Not a fact; no fact ID.
- **Unit B:** F2 Follow-up story (FR-10): deterministic query tools "register their results as new facts" (AD-5), so it appends to the Weekly Run's `facts.json`, since the answer is "attached to the Weekly Run it belongs to". F3 renderer expects Risk Score as a fact ID.
- **Why every AD permits it:** AD-5 says the compute step builds the registry, and also that Follow-up tools register new facts. AD-3 says run outputs are written once and never modified. Appending to the parent registry breaks AD-3; writing a new registry elsewhere leaves the Weekly Run's report unable to resolve the IDs. Facts computed between steps (Risk Score, Signal counts, Alert counts, Earned Schedule figures used for Signals) have no owner.
- **AD fix (tighten AD-5, new AD-14):** the registry is append-only *within* a run and frozen at render. Every code-computed value shown anywhere is a fact, whichever step computes it (compute step, post-processing, query tool). A Follow-up Run is its own run with its own folder and registry that references its parent run ID; its fact IDs are prefixed `q.<followup_run_id>.`; the parent folder is never touched.

---

## C. Run folder and history (AD-3, AD-4)

### H10 (high). F3 writer vs F4 versioning vs F10 demo replay: no folder contract

- **Unit A:** F3 writes `runs/acme-w03-20261125T1015/steerco_pack.pptx` and `run_report.html`.
- **Unit B:** F4 writes `pack_v2.pptx`, `pack_v3.pptx`, then on finalise *deletes* the intermediates (FR-26) and writes `final.pptx` and `send.pptx`; it regenerates the Run Report after Overrides as `run_report_overrides.html` (FR-17). For manual edits (FR-24, Phase 2) the DM opens the latest pptx *in place* in PowerPoint and saves. F10 demo replay looks for `run_report.html` and `steerco_pack.pptx`.
- **Why every AD permits it:** AD-3 says "one folder per run", "never modified", "a new version is a new file". It sets no names, no layout, no week format (the run ID convention leaves `<week>` and `<timestamp>` formats open: `w03`, `2026-W12`, `3`; colons in timestamps break Windows paths), does not say whether a Follow-up Run has its own folder, and does not deal with the PRD's own required deletion (FR-26) or the DM editing a file by hand.
- **What breaks:** demo replay cannot find the current pack or report; FR-26 deletion and AD-3 immutability directly contradict; the DM's in-place save mutates an "immutable" file and F4 cannot tell which version she edited.
- **AD fix (new AD-14, Run lifecycle and folder contract):** fixed layout, written down once:
  `runs/<program_id>/<run_id>/` with `manifest.json` (run kind, parent run, week, seed, clock, status), `facts.json`, `signals.json`, `report/run_report.v<NN>.html`, `pack/steerco.v<NN>.pptx`, `pack/cover_message.v<NN>.txt`, `pack/steerco.final.pptx`, `pack/steerco.send.pptx`, `pack/working.pptx` (the *only* mutable file: the DM edits this; re-reading imports it as the next `v<NN>`). Run ID = `<program_id>-w<NN>-<YYYYMMDDTHHMMSSZ>` from the Clock. Follow-up Runs are sibling folders with `parent_run_id` in the manifest. The finalise use case is the only code allowed to delete files, and only intermediate `steerco.v<NN>.pptx`, logged in the edit log. The current version is the highest `NN`; manifest says which one is final.

### H11 (critical). F2 history reader vs F4/F8 state readers: two sources of truth, and eval runs pollute the Program

- **Unit A:** F2 history story (FR-73) reads last week's `signals.json` from the previous run folder (AD-3: run outputs live in the folder; demo replay reads folders).
- **Unit B:** F4 Override story and F8 lead-time story read run history from StatePort (AD-4 lists "run history" as StatePort state).
- **Unit C:** F8 eval runner runs the full 10-week eval three times (FR-52) through the normal Weekly Run use case, into the same Program database (AD-4: "one SQLite database per Program").
- **Why every AD permits it:** AD-3 and AD-4 both claim run history. Neither says which run is canonical when a week is run twice, nor how eval, smoke, demo-live and real runs are kept apart.
- **What breaks:** "previous week" differs between F2 and F4; eval repeats appear as Program history, carry Overrides into eval runs (contaminating SM-1/SM-4 with the DM's own decisions) and make lead time depend on eval order. Demo replay from a clean clone (FR-67) has no state DB.
- **AD fix (tighten AD-3 and AD-4):** StatePort is the single source of truth for history and current state; run folders are published, immutable *artifacts* and are never read back as state (only by demo replay and humans). Each run has a `run_kind` (live, eval, smoke, demo) and a *state scope*: live runs use `state/<program_id>.sqlite`; each eval/smoke repeat uses a fresh database created from the seed; demo mode replays folders plus a committed demo state snapshot. The canonical run for a week is the latest *completed* live run for that week, recorded by StatePort.

### H12 (high). F4 Override vs F2 history vs F5 Correction: no target identity, no precedence

- **Unit A:** F4 stores a Risk Score Override with `target = "R-3"` (its row in this week's report) and a RAG Override with `target = "Data Migration"` (Workstream name).
- **Unit B:** F2 carry-over (FR-73) looks Overrides up by Signal key (AD-6).
- **Unit C:** F5 Correction (FR-31) "moves a delay to the client side", which changes the Signal's category (2 or 5 → 6), and so its key. After the DM confirms it, F5 writes a Correction row; F4 independently lets the DM dismiss the same Signal.
- **Why every AD permits it:** AD-4 says current state is "derived by query" but not by which function or with what precedence. AD-6 says Overrides carry over by key but Risks, RAG targets and CR Candidates have no defined key; and a Correction that changes the category changes the key.
- **What breaks:** Risk Score and RAG Overrides never carry over; Correction and Override disagree about whether a Signal is live; the Run Report and the pack each pick one (see H13). "Unless the evidence changes" (FR-73) is implemented differently in each story.
- **AD fix (new AD-15, Effective state):** one domain function `effective_view(proposals, decisions)` derives what every renderer and the next run see. Decisions are typed events with `TargetRef(kind, key)` where kind ∈ {signal, risk, rag_workstream, rag_milestone, cr_candidate, number} and key is the Signal key (Risks and CR Candidates *are* Signals), Workstream ID or Milestone ID; never display names or row numbers. Precedence: the latest DM decision wins; a Correction has no effect until a DM confirmation event exists, after which it is a DM decision with `origin=correction`. A recategorisation keeps the Signal's key (key is minted once, H1). "Evidence changed" = the Signal's evidence fingerprint (sorted citation IDs plus the values of the facts it references) differs from the one stored with the decision; then the decision stops applying and the Run Report says so.

### H13 (high). Override applied to the Run Report but not the pack, or applied twice

- **Unit A:** F4 Override story regenerates the Run Report with the DM's statuses (FR-17) and stops.
- **Unit B:** F3 pack is unchanged; its Milestones slide still says Red after the DM set Amber. The readiness check (FR-27) passes because the pack is self-consistent.
- **Unit C:** next week F2 puts last week's Overrides into the analyst prompt as context ("DM set Amber because bugs are cosmetic"), *and* F4's renderer applies them again on output.
- **Why every AD permits it:** no AD says whether Overrides are applied before analysis, after it, or both, or that the pack must be rebuilt from the effective state.
- **AD fix (AD-15):** Overrides never enter prompts as instructions (that is what instruction-type Standing Rules are for, F6); they are applied after analysis, by `effective_view`, once. Both renderers render from the effective view. An Override creates a new Run Report version *and* a new pack version (or flags the pack as stale and blocks finalisation until it is regenerated); the readiness check compares pack statuses with the effective view.

### H14 (medium). StatePort tables: who migrates what, and how keys are stored

- **Unit A:** F4 creates `overrides(target TEXT, ...)` storing the key as `"5|INT-402,WS-2"`; it stores FR-27 justified number mismatches in the same table as a fifth Override kind.
- **Unit B:** F2 stores run Signals with the key as JSON `["5", ["INT-402","WS-2"]]`; F8 counts Override direction (SM-C1) and finds number justifications mixed in, which have no direction.
- **Why every AD permits it:** AD-4 fixes only append-only and plain-SQL migrations; the Deferred section explicitly leaves the schema to grow story by story. Two stories can number their migrations `003_` independently.
- **AD fix (tighten AD-4):** a table ownership list (runs, signals, facts summary: F2; decisions incl. Overrides and justified mismatches as separate kinds: F4; corrections: F5; rules: F6; error_log: F7; edit_log: F4); only the owning application module adds migrations for its tables; others read through named StatePort query methods. One `key_to_str` / `key_from_str` in domain is the only serialization of a Signal key. Migrations are numbered by a single sequence checked in CI (duplicate numbers fail the build).

---

## D. Checks and the Error Log (AD-7)

### H15 (high). F7 check writer vs F6 rule suggester vs F4 DM report: no Error Log shape or taxonomy

- **Unit A:** F7 gate writes one Error Log entry per failed check per attempt: `{type: check_name, ...}`. A Claim that fails twice and passes on the third try leaves two entries.
- **Unit B:** F4 "report a miss" CLI command writes `{type: "wrong speaker", source: "DM"}` free text.
- **Unit C:** F6 rule suggester (FR-36) counts "the same kind of error" three times and proposes a rule.
- **Why every AD permits it:** AD-7 says "every failed check is written to the Error Log", which includes failures the revise loop fixed. FR-45's fields (type, source, run, who found it, check vs person) have no domain model and no fixed type vocabulary.
- **What breaks:** one Claim revised twice in one run = a spurious "3 occurrences" rule suggestion; DM-reported misses never group with check-caught ones; SM-C3 (errors caught by people but missed by checks) cannot be computed.
- **AD fix (new AD-17, Error Log and check taxonomy):** `ErrorLogEntry` is a domain model: `error_type` (closed enum shared by checks and humans: wrong_citation, wrong_speaker, unsupported_claim, leaked_internal_financial, number_mismatch, placeholder, injection, style, ...), `check_id | None`, `run_id`, `target: TargetRef`, `found_by` (check, critic, dm, tech_lead), `attempt`, `outcome` (fixed_by_revision, marked_unverified, reported_miss). FR-36 counts only entries with outcome ≠ fixed_by_revision, deduplicated per (run, target, error_type).

### H16 (medium). F7 hook story vs AD-2 dependency rule: hooks cannot reach StatePort

- **Unit A:** F7 hook story: an SDK hook blocks a disallowed tool call and, per AD-7, writes the Error Log through StatePort, so `hooks` imports `ports`.
- **Unit B:** the import-linter contract from the AD-2 diagram allows `hooks → domain` only, so CI fails; another session "fixes" it with a module-level global sink set at import time.
- **Why every AD permits it:** AD-7 requires the write; the AD-2 diagram forbids the import.
- **AD fix (tighten AD-7 and the AD-2 diagram):** hooks return a `CheckResult` and record it into an injected collector (a callable passed by the application when it builds the hook set); the application writes collected results to the Error Log via StatePort. No hook performs I/O.

### H17 (high). F5 sender vs F7 "Slack recipient check" hook: the hook never fires

- **Unit A:** F7 implements the Slack recipient and content check (FR-48) as an SDK hook, as AD-7 lists it under hooks.
- **Unit B:** F5 sends digests and Alerts from application code through MessagingPort (AD-13), with no agent tool call, so no SDK hook runs.
- **Why every AD permits it:** AD-7 places the check in hooks; AD-1 and AD-13 make sending a code path, not an agent action.
- **What breaks:** the seeded category-3-to-Tech-Lead message (FR-48) goes out; SM-10 fails.
- **AD fix (tighten AD-7, AD-13):** the recipient and content check runs inside the single application service that calls `MessagingPort.send` (a mandatory guard, not a hook), and the Slack adapter refuses messages that do not carry a passed `CheckResult`. Hooks are only for agent tool calls.

---

## E. Shared contracts and configuration (AD-8, AD-11)

### H18 (high). F5 Slack handler vs F4 CLI: inbound actions have no port or use case

- **Unit A:** F5 Bolt app (a long-running process) handles False Positive, Fixing and Confirm buttons and writes Corrections through its own StatePort instance.
- **Unit B:** F4 CLI has no command to confirm a Correction (AD-13: DM review runs in the CLI); the demo's scripted Tech Lead replies (FR-32) are posted to Slack by a script, and replay (FR-67) needs a live Slack connection to reproduce them.
- **Why every AD permits it:** AD-13 defines MessagingPort for *outbound* only. Inbound Slack actions, the DM's confirmations, Tech Lead rule proposals (FR-33) and concurrent writes from a second process are unaddressed; AD-4's "prevents concurrent-write corruption" has no mechanism.
- **AD fix (new AD-18, Inbound actions):** inbound events are normalised by the adapter into domain `InboundAction` models (CorrectionSubmitted, CorrectionConfirmed/Rejected, RuleProposed, RuleConfirmed) and handled by one set of application use cases shared by Slack, the CLI and the demo script (scripted replies are injected as `InboundAction`s, so replay needs no Slack). StatePort's SQLite adapter runs in WAL mode with a busy timeout; every write is one transaction.

### H19 (medium). Config file: one file, many authors, two owners of thresholds

- **Unit A:** F2 adds `thresholds:` and EV crediting to `program.toml`; F7 adds budgets; F8 adds `judge_model` and eval layer spend caps to the same file (AD-9: models per role "in configuration"; AD-11: "one validated config file per Program").
- **Unit B:** F6 check rules (FR-33 "switches on or configures a deterministic check") store a new threshold in StatePort; F2 keeps reading the config file.
- **Why every AD permits it:** AD-11 fixes one file and validation but not the file format, path, root model owner, section ownership, or what is per-Program vs per-eval. Standing Rules are state (AD-4) and can change thresholds, so thresholds have two owners.
- **AD fix (tighten AD-11):** `programs/<program_id>/program.yaml` validated by one root `ProgramConfig` with one section per feature (`extra="forbid"`), each section owned by its feature's story. Eval-wide settings (judge model, layer caps, repeat counts) live in `evals/eval_config.yaml`, not in Program config. Effective thresholds = config overlaid by active check rules, computed by one domain function; rules never rewrite the file.

### H20 (medium). Two homes for agent output schemas

- **Unit A:** F2 defines `agents/risk/schemas.py: SignalOutput` (the layer table says `agents` holds "output schemas").
- **Unit B:** F8 matcher imports `domain.Signal` (AD-8 says every agent returns a Pydantic model *defined in domain*).
- **Why every AD permits it:** the layer table and AD-8 disagree; both can be cited.
- **AD fix (tighten AD-8):** every model that crosses a module boundary (Signal, Claim, segments, CRCandidate, RiskAssessment, Fact, CheckResult, ErrorLogEntry, decisions) is defined only in `domain`. `agents` holds definitions, prompts, Skills and tool wrappers, and imports schemas from `domain`. Remove "output schemas" from the `agents` row.

### H21 (high). F1 generator vs F2 MCP adapter vs F8 answer key: no shared source contract

- **Unit A:** F1 generator (`mcp_delivery_data`, a separate package) writes `transcripts/week_03/standup.json` with utterances indexed `0..n` and weeks as `3`; the answer key cites utterances as `"standup-w3#12"`.
- **Unit B:** F2 MCP adapter validates into `domain.Transcript` with `utterance_id = "T-0003-17"`; F7 Citation existence check uses that format. F8 matcher compares answer-key utterance IDs with Signal citations and finds no overlap.
- **Why every AD permits it:** AD-3 says the generator owns source data; AD-8 says the adapter validates into domain models; AD-2 says `domain` imports nothing from the project, so the generator cannot use domain models and builds its own. The addendum's "common data model" is never made an AD. Week format, utterance ID format and the answer-key schema have no owner.
- **AD fix (new AD-16, Shared source contract):** a small `delivery_contract` package (or a versioned JSON Schema generated from it) defines the common data model, ID formats (Work Item, utterance `<transcript_id>#<n>`, Workstream, Milestone, week `w<NN>`) and the answer-key schema. The generator, the MCP server, the copilot's MCP adapter and `evals` all import it; the copilot's domain models are built from it, and a contract test runs the generator output through the adapter in CI.

### H22 (medium). F2 routing vs F5 Alert rule: who classifies an Alert

- **Unit A:** F2 computes critical path, burn ratio and blocked Dependencies and sets `Signal.level = "critical"` by its own reading of FR-29.
- **Unit B:** F5 recomputes "Alert or digest" from config thresholds and the 3-Alert cap.
- **Why every AD permits it:** routing (§8) is referenced by FR-11 and FR-29 but no AD says where the routing decision lives; both stories satisfy "checks/rules in domain".
- **AD fix (tighten AD-1):** routing is one domain function `route(signal, facts, config) -> Route(recipient, channel, is_alert)` applied in the code post-processing step of the Weekly Run, including the per-Workstream Alert cap. F5 delivers routes; it never decides them.

### H23 (medium). F1/F2 data-gap and quarantine vs F2 report vs F3 pack

- **Unit A:** the MCP adapter story records quarantined records as log lines and raises a `SourceUnavailable` that the pipeline turns into a string notice.
- **Unit B:** the Run Report story expects `DataGap(source, sections_affected, quarantined_count)`; the pack story (NFR-4: Drafts state data gaps too) expects a list of missing sources only.
- **Why every AD permits it:** AD-8 says quarantine and count; the convention table says a failing source becomes a data-gap entry. No shape, no carrier.
- **AD fix (tighten AD-8):** `DataGap` and `QuarantineReport` are domain models carried in the run manifest and the Fact Registry (counts are facts); both renderers and the readiness check read them from there.

---

## Proposed AD changes (consolidated)

| AD | Change | Closes |
| --- | --- | --- |
| AD-1 (tighten) | Full ordered Weekly Run step list incl. code post-processing (scoring, rule-based defects, `route()`), history diff, pack writer and cover message before the gate. Merge is a pure function with fixed rules and Claim-level provenance; no completion-order dependence. | H4, H5, H22 |
| AD-3 (tighten) | Run folders are published artifacts, never read back as state. | H11 |
| AD-4 (tighten) | StatePort is the single source of truth for history; `run_kind` and state scope per run (fresh DB per eval/smoke repeat); canonical run per week; table-ownership list; single key serialization; one migration sequence checked in CI; WAL and transactions. | H11, H14, H18 |
| AD-5 (tighten) | Segment-typed prose (`Text`, `FactRef`, `CitationRef`, `Quote`, `Placeholder`, `DMValue`); numeral ban applies to `Text` only; fact catalog with kind, scope and `internal_financial`; ID grammar from source IDs; one `format_fact`; registry append-only within a run, frozen at render, covers every code-computed value. | H6, H7, H8, H9 |
| AD-6 (tighten) | Key from typed `subject`, not citations; enumerated subject types incl. utterances; empty subject invalid; explicit `continues` chosen from prior keys; key minted once; `subject_refs` / `signal_key` / `matches` as three functions, matcher never compares keys. | H1, H2, H3 |
| AD-7 (tighten) | `verify_and_revise` service for every LLM Draft (Weekly, Follow-up, F4 edits, Critic); hooks do no I/O and report via an injected collector; Slack check is a guard in the send service, not a hook. | H5, H16, H17 |
| AD-8 (tighten) | All cross-boundary models live only in `domain`; `DataGap` and `QuarantineReport` models. | H20, H23 |
| AD-11 (tighten) | Config path, format, root model, section ownership; eval settings outside Program config; effective thresholds = config plus active check rules. | H19 |
| AD-13 (tighten) | Send service with mandatory recipient/content guard; F5 delivers, never decides routes. | H17, H22 |
| AD-14 (new) | Run lifecycle and folder contract: layout, file names, version numbering, `working.pptx` as the only mutable file, Follow-up Runs as sibling folders, run ID and week format, finalise as the only deleter. | H9, H10 |
| AD-15 (new) | Effective state: `effective_view()`, `TargetRef` kinds and keys, precedence (latest DM decision; Corrections only after confirmation), evidence fingerprint for carry-over, Overrides applied once after analysis, both renderers render from it, pack rebuilt or blocked after an Override. | H12, H13 |
| AD-16 (new) | Shared source contract package for the common data model, ID formats and answer-key schema, imported by generator, MCP server, adapter and evals; contract test in CI. | H21 |
| AD-17 (new) | Error Log entry model, closed error-type enum shared by checks and humans, outcome field, pattern counting rule. | H15 |
| AD-18 (new) | Inbound actions normalised to domain `InboundAction`s handled by shared use cases for Slack, CLI and demo script. | H18 |

## Pairs I tried that the spine already blocks

- Two adapters reading the clock differently: AD-10 closes it.
- An agent writing a numeral that reaches a renderer unchecked through the Weekly Run: AD-5 plus the gate close it *for Signals* (the gap is H5/H7, not this).
- A second module opening the SQLite file: AD-4 closes it.
- Model IDs in agent code: AD-9 closes it.
- Slack code outside the adapter: AD-13 plus NFR-8 close it.
