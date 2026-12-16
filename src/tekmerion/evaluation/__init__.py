"""Deterministic evaluation metrics and runners."""

from tekmerion.evaluation.metrics import (
    AggregateMetrics,
    CaseOutcome,
    CategoryMetrics,
    EvaluationCaseResult,
    EvaluationMetrics,
    classify_case_result,
    compute_metrics,
)
from tekmerion.evaluation.runner import (
    EVALUATION_DATASET_KIND,
    EVALUATION_REPORT_KIND,
    EVALUATION_SCHEMA_VERSION,
    EvaluationCase,
    EvaluationDataset,
    EvaluationReport,
    coerce_verification_status,
    run_evaluation,
)

__all__ = [
    "AggregateMetrics",
    "CaseOutcome",
    "CategoryMetrics",
    "EVALUATION_DATASET_KIND",
    "EVALUATION_REPORT_KIND",
    "EVALUATION_SCHEMA_VERSION",
    "EvaluationCase",
    "EvaluationCaseResult",
    "EvaluationDataset",
    "EvaluationMetrics",
    "EvaluationReport",
    "classify_case_result",
    "coerce_verification_status",
    "compute_metrics",
    "run_evaluation",
]
