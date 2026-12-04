# ADR 0004: A judge from another model family

- **Status:** Accepted; built, not yet calibrated (Story 4.3)
- **Date:** Decided 2026-11-25 (architecture spine); recorded 2026-12-02; corrected 2026-12-04 (no free API tier)
- **Grounded in:** AD-9 of the [architecture spine](../../_bmad-output/planning-artifacts/architecture/architecture-agentic-delivery-copilot-2026-11-25/ARCHITECTURE-SPINE.md); FR-51, FR-52, SM-4

## Context

Most eval scores are computed by code against the answer key: IDs, weeks, Signal Categories, levels, statuses and numbers. Some cannot be: tone, whether a non-numeric Claim is supported by its source, whether a Risk is well described. These need an LLM judge. A model tends to rate its own output higher than other models' output ([Panickssery et al., NeurIPS 2024](https://arxiv.org/abs/2404.13076)), and all product agents run on Claude.

## Decision

- The eval judge comes from another model family. The default is Mistral, on prepaid credit. The first plan was its free tier, but [free mode has no API usage any more](https://docs.mistral.ai/admin/billing-usage/usage-limits) (read 2026-12-04). Training on API data can be switched off in the account and must be before any real client data is sent; today all data is synthetic.
- The judge's model is set in configuration and reached through a port (AD-9) that only the evals have; product code cannot import it (checked by import-linter).
- Before a judge score is trusted, the author labels 30 to 50 examples by hand. The eval report states judge-author agreement next to every judge score.
- A judge-based pass/fail threshold is used only if agreement reaches a quadratic-weighted Cohen's kappa of at least 0.6 on at least 15 labelled examples. Below that, the score is reported without a pass/fail.
- The judge scores only what code cannot (FR-51); code-scored cases never go to the judge.

## Alternatives

- **Claude as judge.** Simplest: one provider, one key. It lost because of self-preference bias, which would flatter exactly the outputs we are trying to measure.
- **Author labels only, no judge.** Most trustworthy, but does not scale to three runs per seed over ten weeks (FR-52).
- **Gemini.** Equally valid; Mistral was chosen as the default. The PRD keeps the provider an open question until rate limits are tested on a full eval.

## Consequences

- **Built, not yet calibrated.** [`evals/judge/`](../../evals/judge/) holds the port, the Mistral adapter (standard library only, no new dependency), the labelling command and the calibration; the [rubrics](../../evals/rubrics/) are drafts for the owner. No example is labelled and no judge call has been made, so no judge score exists yet. The steps are in the [guide](../judge-calibration-guide.md).
- The judge has its own command, `copilot-judge`, because `copilot` is product code.
- Whether a Citation supports a statement is also checked in the product by a model, the Citation support verifier on Haiku ([`application/support_verifier.py`](../../src/delivery_copilot/application/support_verifier.py), Story 3.10). It is a Claude model judging Claude output, so it has the self-preference problem this ADR is about. It is therefore measured against the same author labels as the judge (`copilot-judge verifier`), and the Run Report calls its verdicts provisional until that is done. It is not measured yet.
- A second provider adds a key, a rate limit and a data-handling question. The spine records when to revisit: if rate limits break the three-run full eval, or if training on API data cannot be switched off.
- Thresholds for precision, recall and judge score stay provisional until calibration.
