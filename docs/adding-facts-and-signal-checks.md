# Adding facts and a Signal check

Every number the copilot shows or an agent cites is a **fact**: computed by code, held in the run's **Fact Registry**, never produced by an LLM (PRD G-8, AD-5). Code-detected Signals (for example the category 3 overspend Signal) are raised by **Signal checks** that read those facts. Both live in **compute steps**, which are discovered, not listed, so stories that add facts in parallel never edit the same file.

## How a run computes

After the week is loaded, the Weekly Run:

1. Discovers every `compute_<key>` module of `delivery_copilot.domain` and takes its `COMPUTE`.
2. Runs each step's **fact producer** in order (`order`, then `key`). Its facts join the registry; a later step's producer sees every fact registered before it.
3. Runs each step's **Signal check** against the complete registry. Code numbers the proposals `SIG-<week>-<ordinal>` with `assign_signal_id`; a check never sets a Signal ID. The Weekly Run then continues the IDs from the **previous final week** (`domain/history.py`, Story 2.9): a Signal that `signals_link` matches to one still open there keeps its old ID and is `ongoing` (anchors joined, old first); the others are `new`, numbered from 1 in this week; an open one not raised again is `closed`. The week in an ID is the week the Signal was first detected. A check needs to do nothing for this.
4. Hands the result (`ComputeResult`: registry, Signals with continued IDs, failures) to the Run Report as `ReportInputs.computed` and keeps it on `StartedRun.computed`. Once the run folder and page are written, the run, its Signals with status and every fact (exact value) are recorded in the Program's state database, so the next week can compare with it once it is final.

A step whose datasets did not load is **skipped** and one whose fact producer raises `FactComputationError` is **failed** (it registers nothing): both are recorded with their reason and the run continues (NFR-4). A Signal check that raises `FactComputationError` is recorded per step as **signals_failed**: the step's facts stay registered and shown, with a one-line note. A bad fact is a programming error and stops the run: a duplicate fact ID, an unknown namespace, an audience that differs from the namespace rule, a derived-from fact that is not registered, a second currency, or a Signal citing an unregistered fact. A Signal proposal for a week other than the run's raises `ComputeStepError`.

## A compute step is one module

`src/delivery_copilot/domain/compute_<key>.py`:

```python
COMPUTE: Final = ComputeStep(
    key="<key>",  # must equal the module suffix; matches ^[a-z][a-z0-9_]*$
    order=300,  # use your story's reserved Run Report order number
    datasets=("planned_value", "work_items"),  # every dataset the step reads
    facts=_facts,  # (ComputeInputs, FactRegistry) -> Iterable[Fact]
    signals=_signals,  # optional: (ComputeInputs, FactRegistry) -> Iterable[SignalProposal]
)
```

- Both `facts` and `signals` are optional (they default to `no_facts` and `no_signals`), so a Signal-only step (for example a RAID or data-defect check) declares just `signals`.
- Read records with `inputs.records("work_items", WorkItem)` or, for one-object datasets, `inputs.record("contract", Contract)`. Thresholds and Workstreams come from `inputs.config`.
- Raise `FactComputationError` (with a reason the DM can read, no personal data) when the week's data cannot give the figure, for example a role with no cost rate, or two source records whose IDs give the same fact ID.
- Put formulas in a pure domain module (as `domain/finance.py`), tested first against hand-checked values; the compute module only wires records to formulas and formulas to facts.

No other file changes, except one line per new namespace (below).

## A fact

```python
Fact.model_validate(
    {
        "fact_id": fact_id("cpi", "workstream", "WS-INT"),  # -> "cpi.workstream.ws_int"
        "value": cpi,  # Decimal, unrounded
        "unit": FactUnit.RATIO,  # money, ratio, percent, hours, weeks or count
        "derived_from": ("earned_value.workstream.ws_int", "actual_cost.workstream.ws_int"),
    }
)
```

- **ID:** `<namespace>.program`, `<namespace>.workstream.<slug>` or `<namespace>.milestone.<slug>`. Build it with `fact_id`, which lowercases source IDs and turns other characters into `_`.
- **Value:** `Decimal`, never rounded. Rounding happens once, when a renderer calls `resolve_fact` (money half up to 0.01; ratios and weeks to 0.0001; percent and hours to 0.1; counts to whole numbers). A `percent` fact holds a ratio (`0.15`) and is shown times 100 (`15.0%`), as `burn_vs_plan` is.
- **Money:** give `currency` (the contract's); other units take none. A run has one currency.
- **Provenance:** at least one `SourceReference` (dataset, optional record IDs, optional `workstream_id` it was narrowed to) or one derived-from fact that is already registered.
- **Audience:** never set it. It comes from the namespace rule, `FACT_NAMESPACES` in `src/delivery_contracts/facts.py`: internal figures never reach the SteerCo Pack (G-7).
- **Undefined figures** (EAC without Earned Value, burn without Planned Value) are **not registered**. A renderer shows "Not defined yet" for a fact that is absent.

## Namespaces and who owns them

Adding a namespace is a one-line addition to `FACT_NAMESPACES`, with its audience. A fact ID is registered by exactly one step, so parallel stories never collide:

| Namespaces | Scope | Owner |
|---|---|---|
| `planned_value`, `earned_value` (by the crediting rule), `actual_cost`, `budget`, `burn_vs_plan`, `eac` | Program and each Workstream | 2.4 (`compute_finance`) |
| `contract_value`, `approved_change_requests`, `planned_margin`, `forecast_margin`, `margin_vs_plan`, `contingency_reserve`, `contingency_used`, `contingency_remaining` | Program | 2.4 |
| `penalty_exposure`, `bonus_at_risk` | Program and each Milestone | 2.4 |
| `cost_variance`, `schedule_variance`, `cpi`, `spi`, `etc`, `earned_schedule`, `schedule_variance_time`, `spi_time` (VAC and TCPI in Phase 2) | Program and each Workstream | 2.5 (`compute_evm`, order 300) |
| `contingency_drawdown`, `contingency_linked`, `contingency_unlinked` | Program | 2.6 |
| `uat_blocked_scenarios`, `sku_count`, `pareto_sku_count`, `pareto_sku_share`, `pareto_scenario_share` (client-safe) | Program | 6.1 (query session) |
| `sku_blocked_scenarios`, `sku_cumulative_share` (client-safe) | each SKU (`sku.<slug>`) | 6.1 (query session) |
| `dependency_work_items`, `dependency_critical_work_items` (client-safe) | each Dependency (`dependency.<slug>`) | 6.1 (query session) |
| `work_item_logged_hours`, `work_item_estimate_hours` (internal) | each Work Item (`work_item.<slug>`) | 6.1 (query session) |
| `workstream_logged_hours` (internal) | each Workstream | 6.1 (query session) |

A step that needs another story's facts runs after it (higher `order`) and reads them from the registry it is given; it never registers them again.

A drawdown fact has the scope `drawdown.<slug>` (for example `contingency_drawdown.drawdown.cd_018`), and a Signal about a drawdown is anchored with `SignalAnchors(drawdown_ids=...)`, a specific anchor (AD-6).

## A Signal check

A check returns `SignalProposal`s for the run's week, each citing the facts behind it with `FactCitation`, anchored to the records it is about. Thresholds come from the Program config. Example: `compute_finance` raises one category 3 Signal, level High, per Workstream whose `burn_vs_plan` is more than `thresholds.workstream_overspend` over plan, anchored to the Workstream and to its Work Items at local burn (hours logged up to the run week at least `thresholds.alert_burn_ratio`, default 1.5, times their Estimate; `finance.local_burn_work_item_ids`), and citing its burn, Actual Cost and Planned Value facts. The Work Item anchors let it link (D2) to an expected Signal on the Work Items that ran over; the answer key anchors its overspend findings by the same rule (storyline scripts, owner-approved 2026-12-01), and a test pins the config ratio to the generator's.

Signal-only examples:

- `compute_raid` (order 500, Story 2.7) raises one category 5 Signal per Blocked Dependency with a Work Item on the critical path; its level comes from `domain/risk.py` and `risk_matrix` in the Program config, and it cites `contract_value.program` when the Milestone's penalty and bonus set the impact.
- `compute_data_defects` (order 600) raises one category 7 Signal, level Low, per data defect found by the pure rules in `domain/data_defects.py` (Duplicate, Missing Estimate, Due date past at creation, Hours after close), anchored to and citing its Work Items with `WorkItemCitation`.
- `compute_injections` (order 700, Story 3.4) raises one category 7 Signal, level Medium, per source text the keyword check in `domain/injections.py` flags as a suspected prompt injection: an utterance (anchored to its utterance ID, cited with `UtteranceCitation` and its Speaker ID) or a Work Item (`WorkItemCitation`). The description names only the kind of source, never the text. The step declares no required datasets: Transcripts and Work Items are each checked when they loaded, so a gap in one still checks the other. The Weekly Run writes one `injection_suspected` Error Log entry per flagged text from the same `CheckResult` (AD-7). A plain-request injection with no injection phrase is not caught here; the analysts are scored on it (Epic 4). An utterance an analyst reports under `suspected_injections` becomes a category 7 Signal of that analyst's source in `build_run_signals` (`domain/reported_injections.py`), shaped like the keyword Signal and merged with code's keyword Signal on the same utterance; a reported Work Item raises none, and no Error Log entry is written for analyst reports.
- `compute_evm` raises one category 5 Signal (forecast slip), level High, per Workstream whose SV(t) is at least `thresholds.schedule_slip_weeks` weeks behind (default 1), anchored to the Workstream and citing its `schedule_variance_time`, `spi_time` and `earned_schedule` facts. A schedule check never cites money `schedule_variance` or `spi`: near completion Planned Value stops growing, so they drift to 0 and 1 even for a late project, while Earned Schedule keeps measuring the slip in weeks. There is no Program-level Signal (a Signal needs an anchor). Once a scope has earned its whole plan, its Actual Time stops at the week its last value-earning Work Item became Done (Lipke), so a Workstream that finished on time stays at SV(t) = 0 and raises no Signal in later weeks.

## Earned Value crediting rule

`[earned_value] crediting_rule` in the Program config decides how a Work Item earns its Planned Value: `0/100` (default) credits its full Planned Value when it is Done; `50/50` credits half once it has left To Do (its latest status is anything else) and the rest when Done. `compute_finance` applies it to `earned_value`, so every figure derived from EV (EAC, CPI, Earned Schedule, ...) follows it.

## Query tools

A Follow-up question (FR-10, UJ-1) gets its numbers from deterministic query tools, not from a compute step. `domain/queries.py` holds the pure queries (SKUs ranked by the blocked UAT scenarios they are the primary blocker of, with the 80% Pareto set; hours by Work Item in a Workstream; Work Items linked to a Dependency, each with its latest status, whatever it is). `domain/query_session.py`'s `QuerySession(snapshot, registry)` runs one on the loaded week, registers every number as a fact in the run's registry (namespaces above) and returns a Pydantic result in which every number is a `FactValue` (fact ID and the `format_value` text). A fact already registered with the same value, unit and sources is reused, so asking twice adds nothing; a different value for the same ID raises `FactRegistryError`. A missing dataset, an unknown Workstream or Dependency, or a blocked scenario without a primary blocker raises `QueryError` and registers nothing.

`agents/query_tools.py` exposes them as the in-process tools `rank_skus_by_blocked_uat_scenarios`, `hours_by_work_item` and `work_items_blocked_by_dependency` (in `PRODUCT_TOOLS`). The tools are static, so the caller binds the run's session around the agent call with `with bind_query_session(session): ...`. Every data problem (no bound session, invalid arguments, a `QueryError`) comes back as an error result with a fixed reason; a `FactRegistryError` is a programming error and propagates.

## Checking analyst numbers

An analyst never writes a number (G-8): it refers to every quantity as `[[fact:<fact ID>]]`, and the page puts the fact's value in its place. Two pure checks in `domain/number_checks.py` enforce this over an analyst's prose. `analyst_prose(output)` collects every `Statement` text (with the fact IDs of its `FactCitation`s) and every `SuspectedInjection` reason of any `AnalystOutput` subclass as `ProseText(location, text)`, so every analyst reuses them unchanged:

- `no_literal_numbers(texts, *, known_ids, allow_quotes=True, allow_anchor_ids=True)` fails with `number_mismatch` when a digit is left after removing fact tokens and the run's record IDs. `known_ids` comes from `record_ids(snapshot, signals)`: every `*_id` value of the week's valid records (nested ones, such as utterance IDs, included) and the run's Signal IDs. A token only shaped like a record ID (`EUR-1200`, `Q3-2026`) is not removed. By default, text inside double quotes (verbatim quotes, `"…"` or `“…”`, verified word for word by the verification gate) and the RAID anchor IDs `L1`-`L5`, `I1`-`I5` are removed too; a caller turns either off with `allow_quotes=False` or `allow_anchor_ids=False`. The Finance Analyst turns both off, so it can put no figure in a quote. Structured enum and rating fields are not prose, so the check never sees them.
- `fact_ids_known` fails with `wrong_citation` for a malformed token, or a token or `FactCitation` whose ID is not in the run's Fact Registry. It names an unknown ID only when its namespace is in `FACT_NAMESPACES`; any other unknown ID could be arbitrary text (a name, say), so it is only counted, with its locations.

**Limit:** the check sees decimal digits only. Number words ("forty") and other numerals ("½", "²") pass it. The prompts forbid them, and the support verifier (Story 3.10) reads only the Claims `support_pair` selects (see below), so it is no full backstop.

Their details are written by code: locations and unknown fact IDs of a known namespace only, never the offending text. Both run in the verification gate (Story 3.9, `application/verification_gate.py`), once per Claim, beside the gate's other checks; an agent step only chooses its `ClaimRules` (`AgentStep.claim_rules`; the Finance Analyst's `FINANCE_CLAIM_RULES` turn quotes and anchor IDs off). See "The verification gate" below. The runner binds the run's `QuerySession` around the steps and the gate binds it again around the revision calls, so a fact a query tool registered during a call is in the registry before the gate checks it. `split_fact_tokens` splits prose into text and fact references for display.

## The verification gate

Once every analyst call has ended and the Signals were merged, `run_verification_gate` checks every Claim of each completed analyst: each `Statement` and each suspected-injection reason, found by its location (`domain/claims.py`, `analyst_claims`). `check_claim` (`domain/claim_checks.py`) runs, in order:

- `citations_exist`: every Work Item and utterance Citation names a record of the run (`wrong_citation`).
- `speaker_ids_match`: an utterance Citation's Speaker ID is the one who said it (`wrong_speaker`, refs: utterance, cited Speaker ID, actual Speaker ID).
- `quotes_match`: every double-quoted span (`quoted_spans`) is word for word, case and apostrophe style ignored, in a cited utterance or a cited Work Item's title or description, compared unmarked. Said by a speaker the Claim did not cite: `wrong_speaker`; said nowhere: `wrong_citation`.
- `no_literal_numbers` and `fact_ids_known`, with the step's `ClaimRules`.
- `no_person_named` (a pool name as a capitalised word, quotes included; `person_named`) and `no_person_evaluated` (a fixed list of person-judging phrases outside quotes; `person_evaluated`), in `domain/people_checks.py`.

The Claims that passed and that code cannot settle (own words, no figure, at least one cited record and no cited fact: `support_pair` in `domain/claim_support.py`) go to the support verifier (Story 3.10), a Haiku model that judges in batches whether the cited text supports them (`application/support_verifier.py`). It answers with fixed findings only; code writes the reason. A rejected Claim fails `citation_support` (`unsupported_claim`). One it could not judge is kept as unverified with the reason and never sent back. Each failed check of each attempt writes one Error Log entry naming the part, location and attempt. Failing Claims go back to their analyst in one revision call per round (at most `MAX_REVISIONS = 2`): the analyst's own request rebuilt with the DM's request, the rule `agents/prompts/claim_revision.md` and a `<claim-revision>` block (`domain/claim_revision.py`); the answer is a `ClaimRevisionOutput`. Code puts each revised Claim in place (`apply_claim_revisions`), keeping its basis; a revision that does not validate is dropped. Before each round the spend is checked: at the cap no call is made and one `budget_exhausted` entry is written. Each round records one `revision` trace event. A Claim still failing stays in the output and is listed in `AgentPartResult.unverified_claims` with its reason; sections find it by text and Citations (`unverified_index`), and the run's Signals list the Signals resting on one (`RunSignals.unverified_signal_ids`).

## Showing facts

A Run Report section reads `inputs.computed.registry` and shows each figure through `resolve_fact`, linking it to a source list built from the `ResolvedFact` (`anchor`, `sources`, `derived_links`); see `report_section_finance.py` and [Adding a Run Report section](run-report-sections.md).

A section's source list holds only its own step's facts, since each fact's anchor (`fact-<id>`) may appear once on the page; a figure from another step links to that step's section (as Contingency links reserve, used and remaining to Finance).

## Source text is marked

The SourcePort adapter returns every free-text field of Transcripts (each utterance's text) and Work Items (title, description, each acceptance criterion) wrapped as `<untrusted-data>…</untrusted-data>` (`domain/untrusted_text.py`, FR-46). IDs and roles stay unmarked. Equal raw text gives equal marked text, but a check that normalises text before comparing (casefold, whitespace) must call `unmark` first, as the Duplicate rule does, or the markers stick to the first and last word. Anything that shows source text calls `unmark` first too, and the template escapes it. Agent prompts end with the shared rule in `agents/prompts/untrusted_data.md` (`with_untrusted_data_rule`), which says marked text is data, not instructions.
