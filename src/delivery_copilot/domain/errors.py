"""Errors that stop a Weekly Run, most of them before it creates a run folder.

Adapters translate outside failures into these, so the CLI can show one clear message
instead of a stack trace (NFR-4).
"""

from __future__ import annotations


class CopilotError(Exception):
    """Base of every error the copilot reports to the DM as a message."""


class ProgramConfigError(CopilotError):
    """A Program config file is missing, unreadable or invalid; the message names the fields."""


class InvalidRequestError(CopilotError):
    """The DM's request was given but is blank."""


class UnknownProgramError(CopilotError):
    """The Program is not configured, or the source does not serve it."""


class WeekOutOfRangeError(CopilotError):
    """The week lies outside the Program's weeks."""


class SourceUnavailableError(CopilotError):
    """The source cannot be reached at all, so no run can start."""


class RunFolderExistsError(CopilotError):
    """The run folder already exists; runs are never overwritten (AD-14)."""


class RunReportSectionError(CopilotError):
    """A Run Report section is malformed: bad key, title or datasets, or a duplicate key."""


class RunReportTemplateError(CopilotError):
    """A Run Report section has no template partial, or its partial cannot be loaded."""


class FactComputationError(CopilotError):
    """A compute step cannot produce its facts from the week's data, e.g. a rate is missing.

    The compute runner records the step as failed and the run continues (NFR-4). A bad
    fact itself (duplicate ID, unknown namespace) is a programming error and is not this:
    ``delivery_contracts.facts.FactRegistryError`` or a validation error stops the run.
    """


class ComputeStepError(CopilotError):
    """A compute module or step is malformed: no ``COMPUTE``, wrong type, bad key or datasets."""


class StateError(CopilotError):
    """The state database cannot be read or written, or a run cannot be told apart."""


class UnknownRunError(CopilotError):
    """No run with this ID is recorded in the Program's state."""


class RunAlreadyFinalError(CopilotError):
    """The run is already final; a final run never changes (AD-14)."""


class WeekAlreadyFinalError(CopilotError):
    """Another run of the same week is already final; the message names it."""


class RunNotInReviewError(CopilotError):
    """The run has no Run Report page in review, so it cannot be finalised."""


class StaleComparisonError(CopilotError):
    """The run compared with a week that is no longer the previous final week.

    A week was finalised after the run was made, so its Signal IDs and trends are out of date:
    start a new run of the week.
    """


class MissingReasonError(CopilotError):
    """An Override was given no reason, or a blank one; nothing is recorded (FR-25)."""


class InvalidOverrideError(CopilotError):
    """An Override command is malformed, e.g. a likelihood outside 1 to 5; nothing is recorded."""


class UnknownOverrideTargetError(CopilotError):
    """The Override's target is not one of the run's Review Items of that kind."""


class RunReportRegenerationError(CopilotError):
    """The review Run Report page has no Overrides section to update, so nothing is recorded."""


class SourceChangedError(CopilotError):
    """The reloaded week differs from the one a run recorded, so a Follow-up is refused."""


class MissingNoteError(CopilotError):
    """A reported miss was given no note, or a blank one; nothing is recorded (FR-45)."""


class InvalidMissReportError(CopilotError):
    """A reported miss is malformed, e.g. an error type a person does not report."""


class UnknownMissItemError(CopilotError):
    """The reported item is not a record, Signal, Review Item or fact of the run."""


class UnknownPackFactError(CopilotError):
    """A SteerCo Pack text names a fact that is not in the run's Fact Registry."""


class UnknownPackSubjectError(CopilotError):
    """A SteerCo Pack slide names a RAG subject that is not among the run's Review Items."""


class InvalidPackRagError(CopilotError):
    """An effective RAG value for a SteerCo Pack slide is not a RAG Status or "Cannot assess"."""


class PackTextTooLongError(CopilotError):
    """A SteerCo Pack text that cannot continue on another slide is too long to fit its box."""


class PackStyleError(CopilotError):
    """A SteerCo Pack style file is missing, unreadable or invalid; the message names the fields."""
