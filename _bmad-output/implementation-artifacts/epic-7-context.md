# Epic 7 Context: A hiring manager gets the point in minutes and can replay it offline

<!-- Generated from planning artifacts. Regenerate with compile-epic-context if planning docs change. -->

## Goal

Turn the working Phase 1 copilot into evidence a hiring manager can judge in minutes. One command replays UJ-1 offline with no API keys, so a live interview demo cannot fail on network, keys or cost. Prompts are frozen and the headline quality numbers are measured on the held-out seed, so the claim is honest. The operating-model note, five ADRs, readable traces, build-log write-ups and the README first screen tell the story to three readers: Head of AI Operations (adoption and governance, UJ-3), VP Deployment (technical proof, UJ-4) and COO (delivery operations and money, UJ-5). This epic is mostly docs and packaging. Its value depends on being honest: every number is measured or clearly marked as a placeholder, and the repository holds nothing real.

## Stories

- Story 7.1: Demo mode replays UJ-1 offline
- Story 7.2: Frozen prompts and the held-out result
- Story 7.3: Operating model note
- Story 7.4: Architecture section and five ADRs
- Story 7.5: Traces a reviewer can open
- Story 7.6: Build-log write-ups of caught failures
- Story 7.7: README first screen

## Requirements & Constraints

- **Repository hygiene (hard rule):** no API keys, real client data, real names or the author's real career figures anywhere: docs, traces, screenshots, fixtures. All personas and companies are fictional. Every illustrative number is a placeholder labelled with its source. Any outside figure or case is cited to a public source.
- **Demo mode:** `copilot demo` replays from a clean clone with no keys, in under 3 minutes, on a simulated clock. It covers the weekly Run Reports, a Follow-up Run, the DM's review with an Override, and finalisation of the SteerCo Pack. Replayed outputs are committed outputs of real runs, labelled as recorded. A CI job runs the replay with no secrets; when a recorded call misses, the job fails and names the call, and the re-recording procedure is documented. An optional live mode runs one week for real within the normal Weekly Run time.
- **Frozen prompts / held-out seed:** "frozen" means a git tag. The eval runner refuses the held-out seed on any other commit. The held-out seed is chosen and generated only after the tag. The final report shows the development and held-out seeds side by side (3 runs each, median and min–max), reports SM-1 (at least 5 of 6 Phase 1 storylines on time) and SM-2, SM-3, SM-6, SM-9, and takes cost per run and per layer from traces. Before the full evals run, the owner approves the cost estimate. If it is too high, the run uses the 5 key weeks instead of all 10.
- **Operating-model note (`docs/operating-model.md`, 2–3 pages):**
  - **RACI:** the human-vs-agent RACI for the 7 Signal Categories (routing matrix: autonomy, recipient, channel, human step) and the escalation policy.
  - **Guardrails:** G-1 to G-8, each with a one-line reason.
  - **Weekly rhythm:** time per role, marked `[ASSUMPTION]` until measured.
  - **Metrics:** adoption metrics and counter-metrics, each linked to its SM.
  - **Business case:** Value = A (capacity) + B (margin outcome) − C (costs), margin first, with the caveat that freed time counts only if its use is decided in advance. Capacity A = frequency × (time now − time with copilot − review time) − upkeep, in net hours per week. Payback = setup hours ÷ net hours per week. Review time and upkeep are separate lines, never folded into the saving.
  - **Time-baseline protocol:** a task timer, at least 2 weeks manual and 2 weeks with the copilot, and an empty template only. The author's own measurements stay out of the repository.
  - **Monthly pulse survey:** DM and Tech Leads, 1–5 scale plus one open question. Self-reported time is compared with the measured baseline.
  - **Meeting-hygiene rule:** decisions are stated aloud with the owner's name and the date. Linked to G-5 and the Speaker ID check.
  - **Real-data readiness checklist:** consent and data-processing terms, GDPR and provider data handling, AI Act and CNIL, workers' representatives, log retention. Each item names its source.
- **ADRs (`docs/adr/`):** five ADRs, each under one page, with context, decision, alternatives and consequences:
  - Agent SDK rather than LangGraph
  - MCP as the source interface
  - numbers computed by code (G-8)
  - a judge from another model family
  - DM review in the CLI, with Slack for Tech Lead Signals
- **Traces:** one or two Langfuse traces showing a Claim failing the verification gate and the revision that follows. Use public links if the plan allows them, otherwise annotated screenshots. Check each one for credentials and personal data.
- **Build log (`docs/build-log.md`):**
  - an entry per story: what was asked, what was built, what review or tests caught
  - write-ups of the misattribution case and at least one other caught failure, linked to the test, Error Log entry or trace
  - a failure catalogue: known failure modes of agentic management tools, each with this system's countermeasure and a link to its enforcing rule, test or AC. Credit the reference case.
- **README first screen, in order:**
  1. title
  2. 30-second video or GIF (Weekly Run → Run Report → SteerCo Pack); annotated screenshots if the stop rule cuts it
  3. three-line "What this proves" block
  4. the autonomy diagram (the same matrix as the operating-model note)
  5. a visible "Synthetic data, fictional company" label

  Installation, folders and code come after the first screen, with links to the operating-model note, the eval report and the demo. The README says plainly that the author specified the product, the architecture decisions and the evals, and that Claude Code wrote the code under enforced guidelines and TDD.

## Technical Decisions

- **Demo replay:** a replay LLMPort plus a committed StatePort snapshot stored alongside the recorded runs under `runs/`. Recording goes through the recording LLMPort, done once by the owner with her key. The Clock and seeded randomness are injected, so the demo can simulate weeks.
- **Run folder contract:** `runs/<program>/<week>-<timestamp>/`. RunStorePort is the only writer. `final/` is immutable. Replay must not drift from real runs.
- **Prompts and Skills:** versioned files under `delivery_copilot/agents/`. A deterministic CI check keeps storyline-specific strings out of them. The answer key lives only under `evals/`.
- **Agent SDK mechanisms the README must name and link to files:**
  - SDK subagents (Follow-up Run orchestrator)
  - Skills (RAID rubric with the risk matrix, SteerCo guideline)
  - hooks (allow-list, write guard, budget backstop)
  - the verification gate
  - the read-only MCP server
- **Eval numbers:** only LLM-dependent scores from 3 runs (median, min–max) may be quoted. Every number links to the run and trace that produced it. Judge scores carry judge–author agreement.
- **Docs-only stories** (7.3, 7.4, 7.6, 7.7) still meet the Definition of Done: checks green, no real data, owner walkthrough.

## UX & Interaction Patterns

- Write for a reader with three minutes. Put the most important thing first. Use plain English. Hide architecture detail from the operations audience (UJ-3, UJ-5), and put file paths and evidence first for the technical one (UJ-4).
- The autonomy matrix is the main visual. It must match exactly in the README and the operating-model note.
- In demo output, label every replayed item as recorded.

## Cross-Story Dependencies

- 7.1 needs the recording LLMPort (Epic 3), the Follow-up Run (Epic 6) and Overrides and finalisation (Epic 5). Owner step: record the runs once with her API key.
- 7.2 needs all agents built, the eval runner and report generator (Epic 4), and the seed-variability tests (Story 1.8). Owner steps: approve the tag and the cost.
- 7.5 depends on traced runs that include a gate failure and its revision (Epic 3 verification gate and tracing).
- 7.6's failure catalogue links to rules and tests from earlier epics. The misattribution case comes from the Epic 1 trap and the Epic 3 Speaker ID check.
- 7.7 uses the matrix from 7.3, the 30-second video recorded by the owner from the 7.1 demo, and links to 7.2's eval report and the 7.4 architecture section.
- 7.3 is docs-only and independent of code. It references metric definitions (SM-n), the routing matrix and the guardrails. Owner step: review the note.
