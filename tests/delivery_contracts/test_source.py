"""Source interface: the read operations and the datasets each one returns."""

from __future__ import annotations

from collections import Counter

from delivery_contracts.base import ContractModel
from delivery_contracts.source import (
    DATASET_MODELS,
    OBJECT_DATASETS,
    OPERATION_DATASETS,
    PLAN_DATASETS,
    WEEK_OPERATIONS,
    SourceOperation,
)
from mcp_delivery_data.generator import SNAPSHOT_FILES


def test_the_source_has_exactly_the_seven_read_operations() -> None:
    assert [operation.value for operation in SourceOperation] == [
        "list_programs",
        "get_program",
        "get_work_items",
        "get_staffing",
        "get_finance",
        "get_context",
        "get_transcripts",
    ]


def test_every_operation_but_list_programs_is_keyed_by_week() -> None:
    assert set(WEEK_OPERATIONS) == set(SourceOperation) - {SourceOperation.LIST_PROGRAMS}
    assert set(OPERATION_DATASETS) == set(WEEK_OPERATIONS)


def test_week_operations_cover_every_snapshot_file_exactly_once() -> None:
    served = Counter(name for names in OPERATION_DATASETS.values() for name in names)
    assert served == Counter(SNAPSHOT_FILES)


def test_every_dataset_has_a_contract_model() -> None:
    assert set(DATASET_MODELS) == set(SNAPSHOT_FILES)
    assert all(issubclass(model, ContractModel) for model in DATASET_MODELS.values())


def test_single_object_datasets_are_named() -> None:
    assert frozenset({"program", "contract", "contingency_reserve"}) == OBJECT_DATASETS
    assert set(DATASET_MODELS) >= OBJECT_DATASETS


def test_planned_value_is_the_only_forward_plan() -> None:
    assert frozenset({"planned_value"}) == PLAN_DATASETS
    assert set(DATASET_MODELS) >= PLAN_DATASETS
