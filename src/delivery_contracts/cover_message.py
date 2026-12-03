"""The cover message's structured output: the 3-bullet Executive Summary (Story 5.4, FR-21).

The Pack writer drafts the three bullets of the plain-text note the DM sends with the
SteerCo Pack, from the drafted pack's Executive summary, decisions and risk asks. Every
number is a fact token ``[[fact:<fact ID>]]`` from the Executive summary slide; no field
holds a RAG Status, which code adds to the first bullet from the slide's RAG subjects (G-8).
"""

from __future__ import annotations

from delivery_contracts.base import ContractModel, Text


class CoverMessageOutput(ContractModel):
    """The three Executive Summary bullets of the cover message, in order.

    Attributes:
        on_plan: Where the Program is on plan; code puts the statuses before it.
        business_help: Where the business's help is needed.
        approvals: What the SteerCo is asked to approve at the meeting.
    """

    on_plan: Text
    business_help: Text
    approvals: Text
