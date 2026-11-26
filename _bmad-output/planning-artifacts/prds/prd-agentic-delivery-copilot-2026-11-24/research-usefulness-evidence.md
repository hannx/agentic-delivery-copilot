# Evidence check: is the Delivery Copilot useful?

*Research digest, 2026-11-25. Three parallel research passes against the brief's and PRD's assumptions. Verification: **V** = primary source or publisher release opened; **S** = confirmed via search snippet of the primary page; **U** = secondary source only. Vendor-sponsored surveys are marked as weak.*

## Verdicts at a glance

| # | Assumption | Verdict | Strongest evidence |
|---|---|---|---|
| A1 | DMs spend 3–5 h/week per program on reporting | Partly: only vendor data | Lucen survey 3.7 h/week (weak) |
| A2 | Risks and margin drift are caught late; earlier detection reduces overruns | Partly: overruns proven, the "earlier detection helps" link is weak | Flyvbjerg; McKinsey/Oxford; de Bakker 2010 meta-analysis (against) |
| A3 | Scope creep is common and costly | Partly: common yes; fixed-price CR leakage has no data | PMI Pulse 2018: 52% |
| A5 | AI gives real productivity gains for this work | Partly: task-level yes, org-level weak, self-reports unreliable | Brynjolfsson 2023; Dell'Acqua 2023; METR 2025; AU Treasury |
| A8 | Run cost is small vs. hours saved | Supported on cost; value depends on real savings | INSEE/Eurostat labour cost |
| A10 | Human status reporting is reliable enough to override AI | **Contradicted** | Keil et al. 2014: biased 60% of the time, mostly optimistic |
| A4 | Citation checks + human review make output reliable | Partly: errors compound, reviewers miss them | TofuEval; Liu 2023; diarization DER; Parasuraman 2010 |
| A6 | Per-person productivity signals to Tech Leads are acceptable | **Contradicted as designed** | EU AI Act Annex III 4(b); CNIL fines; Siegel 2022 |
| A9 | Automated alerts help Tech Leads | No direct evidence; analogues say noise risk is high | Alert override 49–96% (van der Sijs 2006) |
| A11 | Eval thresholds (P ≥ 0.8, R ≥ 0.7, judge ≥ 4/5) are meaningful | Partly: arbitrary until calibrated | Zheng 2023; Bavaresco 2025; TofuEval |

## 1. Time and productivity

**A1. Reporting time.**
- 3.7 h/week average on project reporting. Lucen (ex-Office Timeline) user survey, 2022, n = 375, 92% US. Weak: vendor sells reporting tools. https://www.lucensoftware.com/blog/study-how-to-save-time-and-money-in-project-reporting (V)
- 60% of knowledge-worker time is "work about work"; France ~66%. Asana Anatomy of Work 2021, n = 13,123. Weak: vendor, self-report, not PM-specific. (S)
- Gartner 2019: 80% of today's PM work eliminated by 2030. Forecast, not measurement; disputed by PMI community. (U)
- PMI forum practitioners: 15 min to 2.5 h/week on stakeholder reports. Anecdotal.
- No peer-reviewed measurement found. **The 3–5 h/week baseline is unmeasured.**

**A5. AI productivity.**
- Customer support: +14% resolutions/hour, +34% for novices, ~0 for experienced agents. Brynjolfsson, Li, Raymond, NBER WP 31161, 2023, n = 5,179. Strong. https://www.nber.org/papers/w31161 (V)
- BCG consultants, preregistered RCT, n = 758: inside the frontier ~12% more tasks, 25% faster, ~40% higher quality; outside it, ~19 pp less likely correct. Dell'Acqua et al., HBS WP 24-013 / Organization Science. Strong. https://papers.ssrn.com/abstract=4573321 (n verified; effect sizes U this session)
- Experienced developers 19% slower with AI while believing they were 20% faster. METR RCT, 2025, 16 devs, 246 tasks. Medium-strong. https://metr.org/blog/2025-07-10-early-2025-ai-experienced-os-dev-study/ (S)
- UK cross-government M365 Copilot: 26 min/day saved (self-reported), 17% saw none; weaker on nuanced, data-heavy work. GDS 2025, 20,000 licences. Medium. https://www.gov.uk/government/publications/microsoft-365-copilot-experiment-cross-government-findings-report (V)
- Australian Treasury: before the trial, 75% expected help with up to half their tasks; afterwards, 59% said little or no help; managers saw no team-efficiency change. Medium. https://evaluation.treasury.gov.au/publications/evaluation-generative-artificial-intelligence (V)
- MIT NANDA "GenAI Divide" 2025: 95% of organisations saw no P&L return; internal builds succeed ~1/3 as often as bought tools. Weak-medium (small n, undefined "return"). (V via The Register)
- Gartner 2025: >40% of agentic AI projects cancelled by end 2027. Analyst forecast. (S)

**A8. Value of an hour (France).** APEC: IT project-management median ~€55k fixed + €4k variable (U); France non-wage labour cost share 32.2% (Eurostat 2024, S). Derived: ~€87k loaded, **~€50–55/h**. 3.7 h/week ≈ €185–205 per DM per week. LLM run cost is cents to euros; the risk is whether hours are really saved once verification time is counted.

## 2. Delivery risk and reporting

**A2. Overruns and early detection.**
- Large IT projects: 45% over budget, 7% over time, 56% less value. McKinsey & Oxford 2012, n = 5,400+. Medium. (S)
- Mean IT cost overrun 27%; 1 in 6 is a black swan averaging +200% cost. Flyvbjerg & Budzier, HBR 2011, n = 1,471. Strong. https://arxiv.org/abs/1304.0265 (V)
- IT overruns follow a power law; averages understate risk. Flyvbjerg et al. 2022, n = 5,392. Strong. https://arxiv.org/abs/2210.01573 (V)
- PMI Pulse 2018: 9.9% of every dollar wasted; 43% over budget, 48% late. Medium (member survey). (V)
- Gartner: >70% of recent ERP initiatives will miss original goals by 2027. Forecast. (S)
- Earned value: CPI stable within 0.10 after 20% completion (Christensen, DoD contracts, S), but not generalisable (Henderson & Zwikael 2008, S).
- **Against:** "very little empirical evidence" that risk management contributes to IT project success. de Bakker, Boonstra & Wortmann, IJPM 2010, meta-analysis. Strong. (S)

**A3. Scope creep.** 52% of projects experienced it, up from 43% five years earlier. PMI Pulse 2018. Medium. (V) No empirical figure on unbilled change requests in fixed-price contracts.

**A10. Status-reporting bias.**
- Project status reports biased 60% of the time, more than twice as often optimistic. Keil, Smith, Iacovou & Thompson, MIT Sloan Management Review 2014. Strong. https://sloanreview.mit.edu/article/the-pitfalls-of-project-status-reporting (V)
- Optimistic biasing lowers reporting quality, which predicts project performance. Iacovou, Thompson & Smith, MIS Quarterly 2009, n = 561. Strong. (S)
- "Mum effect" (Smith, Keil & Depledge, JMIS 2001) and "deaf effect" (Cuellar, Keil & Johnson 2006): bad news is withheld, and discounted when delivered. Medium. (S)
- PMs dropped prescribed risk management before acting on risks; most risks left untreated. Kutsch et al., EJIS 2013. Medium. (S)
- No study measures whether humans overriding automated RAG statuses hide bad news. **Gap the product could measure.**

## 3. AI reliability, governance and alerts

**A4. Reliability of summaries and citations.**
- Summarisation hallucination 1.8–24.2% across models; current frontier models ~6–12%. Vectara leaderboard (HHEM-2.3). Medium (vendor classifier, news text). (V)
- Meeting summaries: 14.7% (MeetingBank) to 24.0% (MediaSum) contain a factual error; GPT-4 as factuality judge only 64–75% balanced accuracy. Tang et al., TofuEval, NAACL 2024. Strong (older models). https://aclanthology.org/2024.naacl-long.251 (V)
- Only 51.5% of generated sentences fully supported by their citations; 74.5% citation precision. Liu et al. 2023 (generative search). Strong. https://arxiv.org/abs/2304.09848 (V)
- Speaker diarization DER 18.8–24.4% on meeting benchmarks; 5.7–10.0% speaker confusion. pyannote 3.1. Medium. (V) **The UJ-1 misattribution is the expected failure, not a rare one.**
- Automation bias affects novices and experts and isn't fixed by practice. Parasuraman & Manzey, Human Factors 2010. Strong. (V)

**A6. Per-person signals.**
- AI that monitors and evaluates workers' performance or behaviour is high-risk. EU AI Act Annex III 4(b). The Art. 6(3) exemption does not apply where the system profiles people. Strong. https://artificialintelligenceact.eu/annex/3/ (V)
- Annex III obligations postponed to **2 Dec 2027** by the Digital Omnibus. Medium (law-firm sources). (U)
- Deployer duties: competent human oversight, logs kept ≥ 6 months, inform workers' representatives and affected workers before use. AI Act Art. 26. Strong. (V)
- CNIL: constant monitoring is generally excessive; a quarterly count is cited as proportionate; prior information; CSE consultation for 50+ employees. Strong. https://cnil.fr/fr/controle-de-lactivite-des-personnes-employees (V)
- CNIL fined Amazon France Logistique €32M (2023), cut to €15M by the Conseil d'État (2025): indicators lawful, 31-day retention of every indicator was not. Strong. (V)
- CNIL fined an SME €40k (2024) for productivity-tracking software: disproportionate, unreliable, no DPIA. Strong. (V)
- Electronic monitoring vs. performance r = −.01; counterproductive behaviour r = .09. Siegel, König & Lazar 2022 meta-analysis, 70 samples. Medium-strong. (S)

**A9. Alerts.**
- Clinicians override 49–96% of drug-safety alerts. van der Sijs et al., JAMIA 2006. Strong, analogous. (V)
- Acceptance drops 30% per extra reminder. Ancker et al. 2017. Medium-strong. (V)
- "Every page should be actionable." Google SRE book. Practitioner guidance. (V)

**A11. Eval thresholds.**
- GPT-4 judge > 80% agreement with humans on chat preferences; position, verbosity and self-preference biases. Zheng et al. 2023. Strong. (V)
- Judge–human agreement "varies widely" across 20 datasets; calibrate per task. Bavaresco et al., ACL 2025. Strong. (V)
- LLM judges recognise and favour their own outputs. Panickssery et al., NeurIPS 2024. Strong. (V)
- No source supports 0.8 / 0.7 / 4 of 5 as meaningful thresholds without human-labelled calibration.

## What this means for the PRD (proposals, for the PM to decide)

1. **Per-developer signals (matrix row 2, G-1).** As designed, the feature is most likely high-risk AI under the AI Act, and CNIL has fined similar tools. Options: lift the signal to the work-item level ("INT-402 is 1.6× over estimate") without naming people; or keep it and add DPIA, CSE consultation, retention limits and worker notice as explicit requirements. Either way, a strong interview point.
2. **RAG overrides (UJ-1 Red → Amber).** The research says human edits skew optimistic. Keep the copilot's original status visible next to the human one, require a reason, log it, and measure override direction as a counter-metric.
3. **Human review alone is not a control.** Errors compound (diarization → summary → citation) and reviewers miss them. Automated checks (citation hook, speaker-ID check) carry the load; human review is the second line. Measure how many seeded errors reviewers catch.
4. **Eval thresholds.** Treat 0.8/0.7/4 of 5 as provisional; calibrate the judge against a small human-labelled set before trusting it; seed misattribution and wrong-citation errors on purpose.
5. **Value claims.** Don't claim 3–5 h/week as fact: run a time baseline (manual vs. copilot week). Tie value to follow-through on flags (acted on, resolved), not flag counts.
6. **Alerts.** Cap alerts per Tech Lead per day, require actionability, and track acknowledged / false-positive rates.
