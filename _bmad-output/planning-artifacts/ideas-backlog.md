# Ideas Backlog: Agentic Delivery Copilot

Ideas captured outside the current PRD scope. None of these is committed; each needs its own brief before it enters a PRD.

## IDEA-1: Regulatory Watch (captured 2026-11-25)

**Trigger.** During the PRD evidence check we found that per-person productivity signals would likely make the copilot high-risk AI under the EU AI Act (Annex III 4(b)), and that CNIL has fined similar tools. Nobody flagged this up front; it surfaced only through research.

**Idea.** A service, plugged into the copilot, that:

1. Tracks regulatory updates: new laws, guidance, enforcement decisions and deadline changes (e.g. AI Act, GDPR/CNIL, sector rules).
2. Maps each update to the copilot's own features and to the Programs it supports. Which areas, data, features or processes does it touch?
3. Flags new or changed risks as RAID entries with citations to the source text.
4. Sends the DM a notification with the update, the affected areas and recommendations: what to change, by when, and how to avoid sanctions and other consequences.

**Open questions for a future brief.**
- Sources: official journals (EUR-Lex), regulators (CNIL, EDPB), law-firm digests? How to keep it reliable and current?
- Scope: only rules that affect the copilot itself, or also rules that affect the client programs it monitors?
- Liability: recommendations must be framed as advisory, not legal advice; route to legal/compliance for confirmation (same Two Keys logic as G-3).
- Fit with the signal routing matrix: probably a new category, "regulatory risk", at the advisory autonomy level.
