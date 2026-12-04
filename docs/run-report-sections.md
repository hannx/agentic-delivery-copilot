# Adding a Run Report section

The Run Report (`runs/<program>/<run_id>/review/run-report.html`) is built by code from the run, then rendered by Jinja2. Its sections are **discovered**, not listed, so stories that add sections in parallel never edit the same file.

## A section is two files

1. **A domain module** `src/delivery_copilot/domain/report_section_<key>.py` that exposes `SECTION`, a `SectionSpec`:

   ```python
   SECTION: Final = SectionSpec(
       key="<key>",  # must equal the module suffix; matches ^[a-z][a-z0-9_]*$
       title="Finance",  # heading shown on the page
       order=200,  # place on the page: take your story's reserved number below
       datasets=("contract", "rate_card"),  # source datasets the section reads
       build=_build,  # ReportInputs -> mapping of values for the partial
   )
   ```

   `build` is pure: it reads `ReportInputs` (run record, loaded week, Program config, run cost) and returns plain values. It never formats HTML. Money stays `Decimal`; round only where the value is shown.

2. **A template partial** `src/delivery_copilot/adapters/templates/run_report/sections/<key>.html.j2`. It sees `section` (`section.data` is what `build` returned, `section.title`, `section.incomplete`) and `report`. Autoescape is on and undefined names fail, so a typo is an error, not an empty cell. Never use `|safe` on run data, never build a template from run data, and never reference anything outside the page (no `http`, `//`, `@import`, `url(`): the page must open offline.

No other file changes. `discover_sections()` imports every `report_section_*` module; a module without `SECTION`, with a `SECTION` that is not a `SectionSpec`, or whose key differs from its name, stops the run with a clear error. A section without a partial stops rendering with an error naming the key.

## Data gaps mark sections incomplete

The data-gap notice lists every source operation that was missing (failed, timed out or turned off) or partial (quarantined records). A section whose `datasets` intersect a notice's datasets is shown with "Incomplete: see data-gap notice", and the notice names it. Declare exactly the datasets the section reads.

Before any compute step or section runs, the loaded week is checked for ID collisions (`domain/id_collisions.py`): two records of one entity type with the same ID stop the run with one `IdCollisionError` naming the entity type and ID, and no run folder is created.

## New run inputs

A story that needs a new input adds a field **with a default** to `ReportInputs` in `domain/run_report.py`. Parallel additions then merge as separate lines.

`ReportInputs.history` (Story 2.9) holds the previous final week, if any, and this run's Signals with their status (`new`, `ongoing`, `closed`); the Signals in `ReportInputs.computed` already carry their final IDs.

`ReportInputs.run_signals` (Story 3.8) holds every Signal of the run after the analysts: code turns each analyst's output into Signals, merges cross-source duplicates with the one link function (sources in the order code, risk, finance, scope; a Signal of a later source merges into the earlier merged Signal it links to best, never into one that already holds its source; the lead keeps its text, anchors and Citations are unions, the level is the highest) and continues the merged list from the previous final week, which assigns every `signal_id` once. Code Signals keep their ordinals ahead of the analysts'; a Risk ID or CR Candidate ID is its Signal's ID. A section reads these IDs through `run_signals_of(inputs)` (`domain/run_signals.py`), which builds them from the other inputs when a test leaves `run_signals` empty; it never numbers Signals itself. The Finance Analyst's Signals are merged whether or not their Claims verified; `RunSignals.unverified_signal_ids` maps each Signal resting on an unverified analyst statement to the reason.

`ReportInputs.agents` (Story 3.2) holds the run's agent steps, the spend cap and the cost from trace data; it is None for a code-only run. The page shows the spend cap line and the run's duration in the header and a "Data-gap notice: missing analysis" after the data-gap notice, naming every analysis whose step did not complete (failed, timed out, stopped at the cap or turn limit, not run). The three analysts run in parallel; each call gets an even share of what is left of the cap, and results are kept in step order. The DM's request reaches every analyst at the end of its user prompt in `<dm-request>` markers (look-alikes neutralised), outside any `<untrusted-data>` block, with the rule `agents/prompts/dm_request.md`; a statement that answers it sets `answers_request`. `ReportInputs.error_log` holds the Error Log entries written during the run.

An agent step's validated output is in `ReportInputs.agents.parts[*].output`, under the step's part. The RAID section reads the `risk` part (Story 3.5): it scores the Risk Analyst's proposal with code (`domain/raid_assessment.py`) and shows each Risk's Risk ID, Risk Score or range ("DM to decide"), anchors, evidence strength, basis labels and Escalation beside the code Signals; when the step did not complete, one note names its status. RAG Statuses are gated by code (`domain/rag_gate.py`): a Workstream's depends on `work_items`, `workstream_budgets`, `planned_value`, `rate_card` and the compute steps `finance` and `evm`, a Milestone's on `milestones`, `dependencies`, `work_items` and the compute step `raid`; if any is a source gap or was not computed, the status reads "Cannot assess" naming the gap, whatever was proposed. Without a completed Risk Analyst every configured Workstream and loaded Milestone is "Cannot assess". Quarantine alone does not trigger it. The Finance Analyst section reads the `finance` part (Story 3.6): it shows each explanation with its topic, basis label and anchors, every `[[fact:<id>]]` token replaced by code with the fact's value from `resolve_fact` and linked to its source list, then the analyst's category 7 proposals; a fact token or Citation the gate found unknown is shown as written, unlinked. The scope section reads the `scope` part (Story 3.7): code turns the Scope Analyst's proposals and its judgements on code's reopened Work Items into CR Candidates (`domain/scope_assessment.py`), each a category 4 Signal whose Signal ID is its CR Candidate ID (numbered in the run's merge), and shown as proposals for the DM. A section never shows a number an agent wrote, except in a Claim it marks unverified.

The verification gate (Story 3.9) runs after the merge: every analyst Claim (each `Statement` and suspected-injection reason) is checked by code and, if it fails, sent back to its analyst at most twice; the outputs in `ReportInputs.agents` are the gated ones, and each step's `AgentPartResult.unverified_claims` lists the Claims still failing with their reason (`revisions` counts the rounds). A section showing analyst statements marks each unverified one inline, "Unverified: <reason>", finding it with `unverified_index(part)` (`domain/claims.py`) by its text and Citations; the RAID, Finance Analyst, Scope and Signals sections do. If the gate revised a Claim or left one unverified, the Signals are merged again from the gated outputs. See [The verification gate](adding-facts-and-signal-checks.md#the-verification-gate).

`ReportInputs.review` (Story 5.1) holds the run's Review Items (what the DM can override: RAG Statuses as gated, Risks, Signals and CR Candidates, each by its stable ID) with its own Overrides, those carried from the previous final week and those that lapse at this run. Effective values are decided only by `effective_state` (`domain/overrides.py`); the Overrides section (order 50) renders through it, and every other section keeps showing the copilot's proposals. The Overrides partial wraps its content in `<!-- overrides:begin -->` and `<!-- overrides:end -->`: recording an Override renders that section alone and splices it into the review page between the markers, so no other section may use them. When `review` is None the section shows the run's own Review Items with no Override.

`ReportInputs.pack` (Story 5.7) holds the outcome of drafting the run's SteerCo Pack: version 1, its open items, its slides and one notice per part missing because a Pack writer call failed, stopped or was not made. The page shows those notices beside the missing analyses. It is None when no pack was asked for (code-only and eval runs).

`ReportInputs.computed` already holds the run's Fact Registry, its code Signals and any compute step that was skipped or failed (Story 2.4). A section never computes a figure itself: it shows facts through `resolve_fact` (the only place values are rounded) and links each to its sources. To add facts or a Signal check, see [Adding facts and a Signal check](adding-facts-and-signal-checks.md).

## Source text on the page

Transcript and Work Item free text arrives marked as untrusted data (`<untrusted-data>…</untrusted-data>`, FR-46). A section that shows such text unwraps it with `unmark` from `domain/untrusted_text.py`; the partial escapes it as usual. No Run Report page may show the marker.

## Reserved order numbers

| Order | Section | Story |
|---|---|---|
| 50 | Overrides (DM review): the DM's values next to the copilot's, carried and lapsed | 5.1 |
| 60 | SteerCo Pack (drafted or not, what is missing, open items of version 1) | 5.7 |
| 100 | Signal status (new, ongoing, closed) | 2.9 |
| 120 | Signals by Signal Category (merged Signals, who raised them, Citations, request) | 3.8 |
| 125 | Verification gate (Claims checked, revisions, unverified Claims) | 3.9 |
| 150 | Trends against the previous final week | 2.9 |
| 200 | Finance (Margin vs Plan, burn) | 2.4 |
| 300 | EVM and Earned Schedule | 2.5 |
| 400 | Contingency | 2.6 |
| 450 | Finance Analyst (explanations of the numbers, checked by the verification gate) | 3.6 |
| 500 | RAID | 2.7 |
| 600 | Data defects | 2.8 |
| 650 | Reopened Work Items | 2.8 |
| 660 | Scope Creep and CR Candidates (Scope Analyst) | 3.7 |
| 700 | Suspected injections (keyword check on source text) | 3.4 |
| 800 | Unowned problems (Phase 2: not collected yet) | 2.2 |
| 810 | Client-caused delays (Phase 2: not collected yet) | 2.2 |
| 900 | Loaded data | 2.2 |
| 950 | Error Log (this run's failed checks) | 3.2 |

Sections with equal order numbers are placed by key.

## Turning a source off

A week operation can be turned off for testing or when a source is known to be broken, in the Program config:

```toml
[[sources]]
module = "mcp_delivery_data.server"
disabled_operations = ["get_transcripts"]
```

or for one run: `copilot run --program PRG-ERP --week 3 --disable-source get_transcripts`. The run completes; the operation is not called and its datasets appear as a data gap with the reason "the source is turned off for this run". `run.json` records the effective source config and the SHA-256 of the canonical JSON of the validated Program config (not of the TOML file, so comments and formatting do not change it).
