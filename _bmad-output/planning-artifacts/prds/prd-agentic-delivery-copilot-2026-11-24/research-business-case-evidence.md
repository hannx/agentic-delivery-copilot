# Evidence check: the business case for freeing DM time

*Research digest, 2026-11-25. Two research passes: (1) can freed DM time be expressed in money; (2) what manager overload and burnout cost the team and the business. Verification: **V** = primary source opened; **S** = search snippet of the primary page; **U** = secondary only.*

## Bottom line

1. **Freed time is not money by itself.** The strongest causal studies find saved time mostly disappears unless a priced decision captures it (a hire avoided, more billable hours).
2. **The chain "admin overload → burnout → worse team → lost profit" is not tested end to end by any study.** Each link has some evidence, but it is stitched together from separate, mostly correlational sources.
3. **The defensible money is in margin protection, not hours.** For one DM, time-capacity value comes to a few thousand euros a year; protecting margin on a multi-million fixed-price program is an order of magnitude larger. Both depend on measured inputs.

## 1. Does time saved turn into value? Mostly not, without a decision

- Copilot field experiment, 66 firms, 7,137 workers: about 2 hours/week less on email, "no broader shifts in task quantity or composition". Dillon, Jaffe, Immorlica, Stanton 2025. Strong. https://arxiv.org/abs/2504.11436 (V)
- Danish admin data, ~25,000 workers in AI-exposed jobs: self-reported savings ~2.8% of hours; effects on earnings and hours above 2% ruled out. Humlum & Vestergaard, NBER w33777. Strong. https://www.nber.org/papers/w33777 (V/S)
- Only 21% of time freed by AI went to higher-value work (n = 1,865). Gartner 2026 press release. Medium. (S)
- Firms must decide in advance where freed capacity goes, or it isn't redirected. Bain Technology Report 2025. Medium. (S)
- Gains lag until processes are redesigned (productivity J-curve). Brynjolfsson, Rock & Syverson, AEJ: Macro 2021. Strong as theory. (S)

## 2. Does DM time on "high-value" work improve outcomes? Correlational only

- $135M of every $1B spent on projects is at risk; $75M (56%) of it is tied to ineffective communication. Highly effective communicators: 80% vs 52% of projects meet goals, 71% vs 37% on time. PMI Pulse In-Depth 2013. Medium-weak: old, self-reported, measures organisational capability, not PM hours. (S)
- PS maturity: 403 firms, on-time delivery 73.4%, utilisation 68.9%; Level 5 vs Level 1 hugely better margins. SPI Research 2025. Medium: sponsored, correlational, maturity bundles many practices. (V)
- Revenue leakage ~4.5% on average vs < 3% for leaders; project margin 37.7%. SPI 2026 via Deltek (vendor). Weak-medium. (V at Deltek)
- No study shows that more PM hours on stakeholder work cause better outcomes. "PMs spend 90% of their time communicating" has no primary source; do not use.

## 3. Is earlier risk detection worth money? Weak

- 171 projects: "no evidence for the delayed issue effect"; late fixes at worst ~3× costlier, not 100×. Menzies et al. 2016/17. Strong. https://arxiv.org/abs/1609.04886 (V) **Do not cite 1:10:100.**
- Cost performance index (CPI) stable within 10% after 20% completion in 86% of 155 DoD contracts (Christensen & Heise 1993, S), not generalisable (Henderson & Zwikael 2008). Overruns are visible early but hard to recover.
- No credible study puts a money value on earlier escalation in IT services.

## 4. Manager overload and its costs

- Middle managers spend almost half their time on non-managerial work; ~3/4 on tasks not tied to talent management. McKinsey 2022, n = 706. Self-reported. (S)
- Managers have 51% more responsibilities than they can manage well (Gartner's own construct); 35% have more direct reports. Gartner 2023, n > 6,000. (S)
- Global manager engagement fell from 30% to 27% (2023 to 2024). Gallup 2025. Dollar figures modelled. (V)
- Managers account for up to 70% of variance in team engagement. Gallup ~2015. Not peer reviewed. (S)
- Top- vs bottom-quartile engagement: 23% higher profitability, 21–51% lower turnover. Gallup Q12 meta-analysis 2024, 3.35M employees. Correlational by Gallup's own statement; about engagement, not overload. (V)
- Depleted leaders show more abusive supervision and less transformational leadership. Byrne et al., Leadership Quarterly 2014, ~172 pairs. (S) Leader-to-team burnout crossover: indirect, small samples. (S)
- PM-specific: ~3/4 of UK project professionals say their main project hurt their wellbeing. APM 2025, n = 1,000. (S) No PMI data links PM burnout to delivery performance.

## 5. Causal evidence on manager quality and turnover

- STAR randomised trial in an IT firm (n = 867): more supervisor support and schedule control cut burnout and later voluntary turnover. Moen, Kelly et al., ASR 2016. Strong, but not about admin load. (S)
- 10th → 90th percentile people-management skill: ~60% lower attrition; no effect on productivity. Hoffman & Tadelis, JPE 2021. Strong. https://www.nber.org/papers/w24360 (S)
- Top- vs bottom-decile boss adds output equal to an extra worker on a 9-person team. Lazear, Shaw & Stanton, JLE 2015. Strong. (S)
- Replacement cost: median 21% of salary for professionals (CAP 2012, 27 studies; 23.5% in 2020 update). Gallup's 0.5–2× is an unsourced heuristic: upper bound only. (S)
- French IT services attrition: no official sector figure; company quotes ~15% (2023), and turnover fell in 2023–24. (U)
- No study shows that cutting managers' administrative time causes better team or financial outcomes.

## A defensible formula

**Annual value = A + B − C**

- **A, capacity value** = N_DM × H × W × (1 − v) × R × P
  - N_DM, W: count. H: overhead hours saved per DM per week, from a measured before/after time study (not self-report). v: share of saved time spent reviewing AI output (measure). R: recapture rate, base 50% (Forrester TEI convention), sensitivity 21% (Gartner) to 75% (Forrester, management time). P: **one** of loaded DM cost (only if a hire is avoided) or bill rate × realisation (only if the hours are sold).
- **B, outcome value** = Δ overrun or revenue-leakage rate × managed revenue × attribution share (25–50%). Δ must come from a pilot vs. control or matched before/after; SPI benchmarks only as context and caps.
- **C, costs** = licences and LLM usage, integration, change management, governance (including AI Act and CNIL compliance work).
- No double counting: hours claimed in A cannot also be the hours that produce B.

### Illustrative order of magnitude (all inputs placeholders until measured)

- **A, one DM:** H = 3.7 h/week (vendor survey, unconfirmed), W = 45, v = 20%, R = 50%, P = €52/h loaded → 3.7 × 45 × 0.8 × 0.5 × 52 ≈ **€3,500 per DM per year**.
- **B, one program:** €3M fixed-price program; leakage reduced from 4.5% to 3.0% (benchmark gap, not measured) × attribution 25% → 0.015 × 3,000,000 × 0.25 ≈ **€11,000 per program per year**.
- Reading: time saved alone is a thin case. The case rests on capturing scope creep as paid change requests and catching overruns early enough to act, and on proving that with a pilot.

## Where the premise was wrong or overstated

1. "Freeing DM time makes money": only through a priced decision; counting 100% of hours is indefensible.
2. "Overload/burnout causes lost profit": plausible, not demonstrated end to end; Gallup's 70% and 23% are about engagement and correlational.
3. "Earlier detection saves 10–100×": folklore; detection is worth money only if someone acts.
4. "High-value work improves outcomes": correlational and dated.
5. Retention urgency is weaker now: IT-services attrition fell in 2023–24.

## Numbers safe to use, with their caveats

1. Managers spend about half their time on non-managerial work (McKinsey 2022, n = 706, self-reported).
2. Professional replacement cost, median ~21% of salary (CAP 2012).
3. People-management quality cuts attrition ~60% top vs bottom decile (Hoffman & Tadelis 2021), the best causal link between manager quality and business outcome, though not about admin load.
4. Freed time is mostly not reinvested without a decision (Dillon et al. 2025; Gartner 2026: 21%).
5. Scope creep in 52% of projects (PMI 2018), and revenue leakage ~3–4.5% in professional services (SPI, sponsored): context for the margin-protection case.
