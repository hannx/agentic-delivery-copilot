# ADR 0005: DM review in the CLI, Slack for Tech Lead Signals

- **Status:** Accepted. CLI review built; Slack part planned for Phase 2 (Epic 8)
- **Date:** Decided 2026-11-25 (architecture spine); recorded 2026-12-02
- **Grounded in:** AD-13, AD-7 of the [architecture spine](../../_bmad-output/planning-artifacts/architecture/architecture-agentic-delivery-copilot-2026-11-25/ARCHITECTURE-SPINE.md); F4, F5, NFR-8, FR-30, FR-31, FR-48

## Context

The DM reviews a whole week: Overrides with reasons, Follow-up questions, finalisation, and later edits to the SteerCo Pack. Tech Leads need a short Tech Lead Digest and critical-path Alerts where they already work. Nothing may reach Stakeholders without the DM, and the review logic must not depend on one messenger (NFR-8).

## Decision

- **DM review runs in the CLI** ([`cli/main.py`](../../src/delivery_copilot/cli/main.py)): `copilot run`, `ask`, `finalise`, `override` ([`cli/override.py`](../../src/delivery_copilot/cli/override.py)) and `report-miss` ([`cli/report_miss.py`](../../src/delivery_copilot/cli/report_miss.py)). An Override, for example, is validated into one typed command ([`domain/override_commands.py`](../../src/delivery_copilot/domain/override_commands.py)) and handled by one application handler ([`application/overrides.py`](../../src/delivery_copilot/application/overrides.py)), whatever channel built it, so a later channel reuses the same handler.
- **Slack is for Tech Lead Signals and notifications to the DM only** (Phase 2): the Tech Lead Digest, critical Alerts, Corrections the DM confirms, and rules to confirm. If one Weekly Run produces 3 or more critical Alerts for one Workstream, they go to the DM instead; the threshold is a per-Program config value (FR-29, marked `[ASSUMPTION]` in the PRD).
- **Every outbound message goes through a MessagingPort** (Phase 2, not built), which runs the routing, no-money (G-2) and no-people (G-1) checks before any send. No component can send to Stakeholders; the DM sends herself.

## Alternatives

- **DM review in Slack too.** One place for everything. It lost because a week's review is long work on files (Run Report, pack versions), and the core flow would depend on a messenger.
- **A web app for review.** Out of scope for a local-only MVP: it adds hosting, authentication and deployment.
- **CLI only, no Slack.** Simplest. It lost because Tech Leads would not run a CLI, and timely Alerts are a product goal (F5).

## Consequences

- The core flow runs on one machine with no messenger; the Run Report is a local HTML page.
- **Not yet built:** Slack, the MessagingPort, the Tech Lead Digest and Alerts (Epic 8, Phase 2). Today there is no messaging port in [`ports/`](../../src/delivery_copilot/ports/), and the SDK adapter refuses any agent tool that could send email, post to a channel or reach Stakeholders ([`agents/toolbox.py`](../../src/delivery_copilot/agents/toolbox.py)).
- Conversational and manual .pptx edits of the SteerCo Pack (Stories 5.6, 5.7) are not built either; the CLI review today covers Overrides, Follow-up questions, reported misses and finalisation.
- When Slack arrives, it runs as a local Socket Mode listener sharing the Program's state, and Slack-specific code stays inside its adapter (NFR-8 test).
