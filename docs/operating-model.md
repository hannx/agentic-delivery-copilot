# Operating model

How a delivery team runs with the copilot: who decides, the weekly rhythm, how adoption and value are measured, and what real data needs first. All data here is synthetic and fictional.

**Numbers** are a cited study result (no eval report exists yet, Stories 4.5 and 7.2), `[ASSUMPTION]` (owner to confirm or measure), `[PLACEHOLDER: source]` (outside benchmark, context only), or `[PRD cap]` / `[config]` (design limit, not a result: [PRD][prd], [Program config](../config/programs/PRG-ERP.toml)).

**What exists today.** Built: Weekly Run, Run Report, analysts, Follow-up Run, read-only MCP server, verification gate with its Citation support verifier (Story 3.10: not yet measured against the author's labels), Overrides, Error Log, guard hooks, DM-reported misses (Story 5.8), eval runner and eval report (Epic 4), and the cross-family eval judge (Story 4.3: not yet calibrated or run). SteerCo Pack: template, Pack writer, cover message, client-safe and number checks, DM edits with versions and an edit log (Stories 5.2–5.6), part of the Weekly Run, with readiness checks, finalisation and the send copy (Story 5.7), tested with a faked model.
Phase 2: Slack and Tech Lead Digest (Epic 8), Standing Rules (Epic 9), Critic agent (Epic 10). Vision: technical telemetry.

## 1. Who decides what

The copilot proposes; people decide. A Signal's Signal Category fixes the copilot's autonomy ([PRD §8][s8]; [`SignalCategory`](../src/delivery_contracts/answer_key.py)). R = does, A = decides, C = consulted, I = informed.

| # | Signal Category | Copilot autonomy | Recipient | R | A | C | I | Status |
|---|---|---|---|---|---|---|---|---|
| 1 | Technical telemetry | Full | Tech Lead and developers | Copilot | Tech Lead | Developers | DM (aggregates only) | Vision |
| 2 | Local burn (Work Item, never a person) | Full (warning) | Tech Lead | Copilot | Tech Lead | — | — | Phase 2 (Epic 8) |
| 3 | Systemic overspend | Analysis for DM only; never sent to the Tech Lead directly | Delivery Manager | Copilot | DM | Tech Lead (by the DM) | — | Built |
| 4 | Hidden Scope Creep | Candidate collection (draft CR register) | Delivery Manager | Copilot | DM | — | Stakeholders (approve the CR at SteerCo) | Built |
| 5 | Risk Scores, RAG Statuses and RAID | Advisory: proposes, never sets | Delivery Manager | Copilot | DM | — | — | Built |
| 6 | Escalation to the client | None: drafts only | Stakeholders, sent by the DM | Copilot (Draft), DM (send) | DM | — | Stakeholders | Built (Stories 5.2–5.7) |
| 7 | Data quality and integrity | Full (flag only; never corrects source data) | Delivery Manager | Copilot | DM | Data owner | — | Built |

Channel: Run Report for rows 3–5 and 7; Slack for rows 1–2 (Phase 2); SteerCo Pack for row 6. This table is the source for the README autonomy diagram (Story 7.7).

**Escalation policy.**

- **Alone:** rows 1, 2 and 7, only to flag or warn; never changes source data, sets a status or sends to Stakeholders.
- **Proposes, the DM decides:** rows 3 to 5 (RAG Statuses, Risk Scores, Change Requests). An Override keeps the original visible, with a reason ([`overrides.py`](../src/delivery_copilot/domain/overrides.py)).
- **Only people:** anything reaching the client (row 6); the DM sends the SteerCo Pack; the copilot sends nothing. Tools that could reach people are refused ([`domain/guards.py`](../src/delivery_copilot/domain/guards.py), SM-10).
- **Tech Lead to DM (Phase 2, Epic 8):** categories 3–6 never go to a Tech Lead directly. 3 or more critical Alerts `[PRD cap]` per Workstream `[ASSUMPTION]` in one run go to the DM instead. A Correction changing the DM's view needs the DM's confirmation.
- **Unverified Claims:** a failing Claim is revised at most 2 times `[PRD cap]`, then reaches the DM marked unverified, never dropped ([`verification_gate.py`](../src/delivery_copilot/application/verification_gate.py)).

## 2. Guardrails

| ID | Rule | Why | Enforced by |
|---|---|---|---|
| G-1 | Work Items, not people | Rating workers is high-risk AI (AI Act Annex III 4(b)) | [`people_checks.py`](../src/delivery_copilot/domain/people_checks.py) |
| G-2 | Financial Barrier: no money to engineers | Tech Leads own quality and timing, not margin | Phase 2 (Epic 8, FR-48) |
| G-3 | Two Keys for external communication | A wrong quote or date sent to the client cannot be taken back | Speaker ID and quote checks ([`claim_checks.py`](../src/delivery_copilot/domain/claim_checks.py)); DM finalisation ([`final_pack.py`](../src/delivery_copilot/application/final_pack.py)); SOW/date checks to build |
| G-4 | Visible Overrides | Status reports are biased about 60% of the time, mostly toward optimism (Keil et al. 2014) | [`overrides.py`](../src/delivery_copilot/domain/overrides.py) |
| G-5 | Automated checks first, human review second | Reviewers miss AI errors (automation bias) | [`claim_checks.py`](../src/delivery_copilot/domain/claim_checks.py), [`error_log.py`](../src/delivery_contracts/error_log.py) |
| G-6 | Alert discipline | Alert overload makes people ignore alerts | Phase 2 (Epic 8, FR-29) |
| G-7 | Client-safe SteerCo Pack | Integrator margin and rates are confidential | [`client_safe.py`](../src/delivery_copilot/domain/client_safe.py), [`pack_checks.py`](../src/delivery_copilot/domain/pack_checks.py); revise at most 2 times, then unverified ([`pack_writer.py`](../src/delivery_copilot/application/pack_writer.py)); edits warn ([`pack_edits.py`](../src/delivery_copilot/domain/pack_edits.py)) |
| G-8 | Numbers and rules come from code, not the LLM | A hallucinated margin figure is unacceptable | [`number_checks.py`](../src/delivery_copilot/domain/number_checks.py), `domain/compute*.py` |

Also: allow-list, write guard, spend cap ([`hooks/guards.py`](../src/delivery_copilot/hooks/guards.py)); "Cannot assess" over missing data ([`rag_gate.py`](../src/delivery_copilot/domain/rag_gate.py)); injection flags ([`injections.py`](../src/delivery_copilot/domain/injections.py)).

## 3. Weekly rhythm

Thursday and Friday (as in UJ-1) `[ASSUMPTION]`; times stay `[ASSUMPTION]` until measured (section 6).

| When | What | Who | Time |
|---|---|---|---|
| Thursday morning | Starts the Weekly Run from the CLI | DM | 5–15 min machine time `[PRD cap]` |
| Thursday | Reviews the Run Report, Overrides, Follow-up Run | DM | `[ASSUMPTION]` |
| Thursday | Edits, finalises and sends the SteerCo Pack | DM | `[ASSUMPTION]` (edits: `copilot edit`, Story 5.6; finalise: Story 5.7) |
| After each Weekly Run | Reads the Tech Lead Digest; Corrections to Alerts | Tech Lead | `[ASSUMPTION]` (Epic 8) |
| Friday | SteerCo with Stakeholders | DM | unchanged |
| Monthly | Pulse survey (section 7) | DM, Tech Leads | `[ASSUMPTION]` |
| Quarterly | Standing Rule review | DM | `[ASSUMPTION]` (Epic 9) |

## 4. Adoption metrics and counter-metrics

| Adoption metric | What it shows | Linked to |
|---|---|---|
| Share of SteerCo Packs approved without edits | Drafts usable as they are; from the edit log ([`pack_versions.py`](../src/delivery_copilot/domain/pack_versions.py)) | [SM-7][sm] |
| Edits per pack | Rework per Draft; from the edit log | [SM-7][sm] |
| Signals acted on | Signals are used, not just read | [Business outcome, PRD §7][sm] (real Programs only) |
| Corrections per Alert | Tech Leads engage with Alerts; Phase 2 (Epic 8) | no SM yet (FR-58); related: [SM-C2][sm] |

| Counter-metric (never optimised) | The warning it gives | Linked to |
|---|---|---|
| Override direction (share that softens) | Optimism or rubber-stamping; counted by [`direction_counts`](../src/delivery_copilot/domain/overrides.py) | [SM-C1][sm] |
| Alert false-positive rate | Catching more by alerting more; Phase 2 (Epic 8) | [SM-C2][sm] |
| Errors caught by people but missed by checks | Checks testing too little ([Error Log](../src/delivery_contracts/error_log.py); DM-reported misses: `copilot report-miss`, Story 5.8) | [SM-C3][sm] |
| Cost and time per Weekly Run within caps | Completeness bought with unbounded runs | [SM-C4][sm] |

## 5. Business case

**Value = A (capacity) + B (margin outcome) − C (costs)**, margin first.

**B, margin outcome** = change in the overrun or revenue-leakage rate × managed revenue × attribution share. The change needs a pilot with a control or matched before/after, not synthetic data. Attribution share 25–50% `[ASSUMPTION]` (source: [business-case research][bc]). Context only: revenue leakage about 4.5% on average, under 3% for leaders `[PLACEHOLDER: SPI 2026 via Deltek, vendor]`; Scope Creep in 52% of projects `[PLACEHOLDER: PMI Pulse 2018]`. B comes from CR Candidates that become paid Change Requests and overrun Signals acted on in time.

**A, capacity** (review time and upkeep as their own lines):

> **net hours per week = frequency × (time now − time with the copilot − review time) − upkeep**
>
> **payback period (weeks) = setup hours ÷ net hours per week**

Zero or negative net hours means no payback: report it as a cost. Net hours become money only through a prior decision: a hire avoided (loaded cost) or hours sold (bill rate × realisation), never both. Otherwise freed time mostly disappears: Microsoft 365 Copilot users in 66 firms spent about 2 hours a week less on email, with no broader change (Dillon et al. 2025); only 21% of AI-freed time went to higher-value work (Gartner 2026). Hours counted in A cannot also count in B.

**C, costs:** LLM usage per run (from traces, FR-54; unmeasured yet; spend cap USD 5 `[config]`), integration, change management, governance (section 9).

## 6. Time-baseline protocol

Feeds [SM-8][sm].

Time each task in the template with a task timer, never recall: at least 2 weeks `[PRD cap]` manual, then at least 2 weeks `[PRD cap]` with the copilot, same Program. Results stay outside this repository; only the empty template is here.

| Line | Manual weeks | Copilot weeks |
|---|---|---|
| Frequency (times per week) | | |
| Status collection (h per occurrence) | | |
| Reconciling hours with budget (h per occurrence) | | |
| SteerCo Pack preparation (h per occurrence) | | |
| Edits (h per occurrence) | | |
| Time now (total h per occurrence) | | n/a |
| Time with the copilot (total h per occurrence) | n/a | |
| Review time of copilot output (h per occurrence) | n/a | |
| Upkeep (h per week) | n/a | |
| Setup hours (one-off) | n/a | |
| Net hours per week (section 5) | n/a | |
| Payback period (weeks) | n/a | |

## 7. Monthly pulse survey

Feeds [SM-8][sm]. DM and Tech Leads `[ASSUMPTION]`; each item on a 1–5 scale `[PRD cap]`, plus one open question.

- **DM:** SteerCo preparation load; trust in Drafts; time taken. *Open:* what did freed time go to?
- **Tech Lead:** usefulness of Alerts and the Tech Lead Digest; time lost to false alarms. *Open:* what should the copilot stop sending?

Self-reported time is checked against the baseline (section 6), gap reported: developers felt 20% faster while 19% slower (METR 2025).

## 8. Meeting-hygiene rule

**Decisions are stated aloud, with the owner's name and the date**, e.g. "Decision: we move Mock Cutover. Owner: Anya (fictional DM of UJ-1). Date: Thursday the twelfth." The Speaker ID check can then confirm who decided ([`speaker_ids_match`](../src/delivery_copilot/domain/claim_checks.py), FR-39). This limits the misattribution risk of G-5.

## 9. Readiness checklist for real data

Required before a real Program is connected. Not legal advice.

| Item | Source |
|---|---|
| Client consent and data-processing terms | GDPR Art. 28 |
| Lawful basis, minimisation, impact assessment | GDPR Art. 6, 5(1)(c), 35 |
| LLM provider on a paid, no-training tier; transfer terms reviewed | GDPR Art. 28, 44–46 |
| AI Act deployer duties if a Signal could evaluate people | AI Act Art. 26; Annex III 4(b) (postponed to 2 Dec 2027 by the Digital Omnibus, per law-firm sources; check current status) |
| No constant employee monitoring; workers informed first | [CNIL guidance](https://cnil.fr/fr/controle-de-lactivite-des-personnes-employees) |
| Workers' representatives informed and consulted | AI Act Art. 26(7); French Labour Code L2312-8, L2312-38; CNIL guidance |
| Log and trace retention limited and documented | AI Act Art. 26(6) (at least 6 months); GDPR Art. 5(1)(e); CNIL Amazon France Logistique decision (2023) |
| Personal data redacted from traces and logs | GDPR Art. 32; FR-43 ([`redaction.py`](../src/delivery_copilot/domain/redaction.py)) |


**Sources.** [Dillon et al. 2025](https://arxiv.org/abs/2504.11436); [METR 2025](https://metr.org/blog/2025-07-10-early-2025-ai-experienced-os-dev-study/); [Keil et al. 2014, MIT Sloan Management Review](https://sloanreview.mit.edu/article/the-pitfalls-of-project-status-reporting); Gartner 2026 press release; SPI Research 2026 via Deltek; PMI Pulse of the Profession 2018. Details: [usefulness research][ue] and [business-case research][bc].

[prd]: ../_bmad-output/planning-artifacts/prds/prd-agentic-delivery-copilot-2026-11-24/prd.md
[s8]: ../_bmad-output/planning-artifacts/prds/prd-agentic-delivery-copilot-2026-11-24/prd.md#8-constraints-and-guardrails-signal-routing-and-agent-autonomy
[sm]: ../_bmad-output/planning-artifacts/prds/prd-agentic-delivery-copilot-2026-11-24/prd.md#7-success-metrics
[ue]: ../_bmad-output/planning-artifacts/prds/prd-agentic-delivery-copilot-2026-11-24/research-usefulness-evidence.md
[bc]: ../_bmad-output/planning-artifacts/prds/prd-agentic-delivery-copilot-2026-11-24/research-business-case-evidence.md
