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
