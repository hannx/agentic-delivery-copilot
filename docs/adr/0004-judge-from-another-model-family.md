# ADR 0004: A judge from another model family

- **Status:** Accepted, not yet built (Story 4.3, backlog)
- **Date:** Decided 2026-11-25 (architecture spine); recorded 2026-12-02
- **Grounded in:** AD-9 of the [architecture spine](../../_bmad-output/planning-artifacts/architecture/architecture-agentic-delivery-copilot-2026-11-25/ARCHITECTURE-SPINE.md); FR-51, FR-52, SM-4

## Context

Most eval scores are computed by code against the answer key: IDs, weeks, Signal Categories, levels, statuses and numbers. Some cannot be: tone, whether a non-numeric Claim is supported by its source, whether a Risk is well described. These need an LLM judge. A model tends to rate its own output higher than other models' output ([Panickssery et al., NeurIPS 2024](https://arxiv.org/abs/2404.13076)), and all product agents run on Claude.

## Decision

- The eval judge comes from another model family. The planned default is Mistral on its free tier, acceptable only because all data is synthetic; real client data would need a paid tier that does not train on API data.
- The judge is one more model role set in configuration and reached through a port (AD-9), never called from agent code.
- Before a judge score is trusted, the author labels 30 to 50 examples by hand. The eval report states judge-author agreement next to every judge score.
- A judge-based pass/fail threshold is used only if agreement reaches Cohen's kappa of at least 0.6. Below that, the score is reported without a pass/fail.
- The judge scores only what code cannot (FR-51); code-scored cases never go to the judge.

## Alternatives

- **Claude as judge.** Simplest: one provider, one key. It lost because of self-preference bias, which would flatter exactly the outputs we are trying to measure.
- **Author labels only, no judge.** Most trustworthy, but does not scale to three runs per seed over ten weeks (FR-52).
- **Gemini free tier.** Equally valid; Mistral was chosen as the default. The PRD keeps the provider an open question until rate limits are tested on a full eval.

## Consequences

- **Not yet built.** There is no judge code and no `mistralai` dependency in [`pyproject.toml`](../../pyproject.toml). Today [`copilot eval`](../../evals/command.py) scores only code-scored cases (traps, detail cases, the Follow-up case and errors caught by people).
- Whether a Citation supports a statement is also checked in the product by a model, the Citation support verifier on Haiku (Story 3.10, backlog). The verification gate has a slot for it (`SupportVerifier` in [`application/verification_gate.py`](../../src/delivery_copilot/application/verification_gate.py)); no verifier is wired in yet.
- A second provider adds a key, a rate limit and a data-handling question. The spine records when to revisit: if free-tier limits break the three-run full eval, or if training on API data cannot be switched off.
- Thresholds for precision, recall and judge score stay provisional until calibration.
