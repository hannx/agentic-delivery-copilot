# ADR 0003: Numbers are computed by code, not the LLM

- **Status:** Accepted, built
- **Date:** Decided 2026-11-25 (architecture spine); recorded 2026-12-02
- **Grounded in:** AD-5, AD-7 of the [architecture spine](../../_bmad-output/planning-artifacts/architecture/architecture-agentic-delivery-copilot-2026-11-25/ARCHITECTURE-SPINE.md); G-8, FR-13 to FR-15, FR-39, FR-42, SM-2

## Context

The Run Report and the SteerCo Pack carry Margin vs Plan, burn, Earned Value, forecasts and Risk Scores. A wrong figure in a margin forecast shown to a client is not acceptable, and models make arithmetic and copying mistakes. Code is cheaper, faster and repeatable (G-8).

## Decision

Code computes every number; the model only refers to it.

- **Compute.** Pure domain functions ([`domain/compute_finance.py`](../../src/delivery_copilot/domain/compute_finance.py), [`domain/compute_evm.py`](../../src/delivery_copilot/domain/compute_evm.py) and the other `compute_*` modules), run by [`application/compute.py`](../../src/delivery_copilot/application/compute.py), fill a per-run **Fact Registry**. Each fact has an ID, a `Decimal` value, a unit, an audience and source references ([`delivery_contracts/facts.py`](../../src/delivery_contracts/facts.py)).
- **Refer.** Agents write a fact token `[[fact:<id>]]` instead of a number. Digits are allowed only in record IDs, verbatim quotes and the 1 to 5 likelihood and impact ratings; the Finance Analyst gets neither exemption ([`domain/finance_analyst_review.py`](../../src/delivery_copilot/domain/finance_analyst_review.py)).
- **Resolve.** One function, `resolve_fact` in [`domain/facts.py`](../../src/delivery_copilot/domain/facts.py), formats values for every page; a fact's value is rounded only there. Agent and source text is autoescaped and never evaluated as a template ([`adapters/run_report_html.py`](../../src/delivery_copilot/adapters/run_report_html.py), [`adapters/followup_report_html.py`](../../src/delivery_copilot/adapters/followup_report_html.py)).
- **Check.** The verification gate ([`application/verification_gate.py`](../../src/delivery_copilot/application/verification_gate.py)) runs [`domain/number_checks.py`](../../src/delivery_copilot/domain/number_checks.py) on every Claim: no literal number may remain and every fact token must exist. A failing Claim is sent back at most twice, then kept and marked unverified (AD-7).
- **Query.** In the Follow-up Run, rankings and sums come from query tools ([`agents/query_tools.py`](../../src/delivery_copilot/agents/query_tools.py)) that register each result as a new fact.

## Alternatives

- **The LLM writes numbers; code verifies them afterwards.** It lost because matching numbers in free text is fragile (formats, rounding, units) and each mismatch costs a retry. Prevention is cheaper than detection. The number check stays only as a safety net.
- **The LLM calls a calculator tool and copies the result.** It lost because the copy can still go wrong, and a typed number has no source.
- **Templates only, no LLM prose.** Safe, but loses the explanations and judgments the DM needs.

## Consequences

- Every number on a page traces to a fact and its source records, which is what SM-2 measures.
- Finance and EVM figures are unit-tested against hand-checked values and the answer key, with no model call.
- An analyst that writes a digit fails the gate and is revised.
- Numbers the DM supplies in conversational edits (Story 5.6, not yet built) will need the justification of FR-27.
- The SteerCo Pack and its client-safe check on fact audience (Stories 5.2 to 5.5) are not yet built; today the facts reach the Run Report and Follow-up answers.
