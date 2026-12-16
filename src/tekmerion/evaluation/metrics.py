"""Deterministic evaluation metrics with explicit undefined-denominator handling."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum

from tekmerion.citations.verification import (
    CitationVerificationResult,
    VerificationStatus,
)


class CaseOutcome(str, Enum):
    """Binary acceptance outcome for one exact-match evaluation case."""

    EXACT_MATCH_SUCCESS = "exact_match_success"
    EXPECTED_REJECTION_SUCCESS = "expected_rejection_success"
    UNEXPECTED_ACCEPTANCE = "unexpected_acceptance"
    UNEXPECTED_REJECTION = "unexpected_rejection"

    @property
    def is_success(self) -> bool:
        return self in (
            CaseOutcome.EXACT_MATCH_SUCCESS,
            CaseOutcome.EXPECTED_REJECTION_SUCCESS,
        )


@dataclass(frozen=True)
class EvaluationCaseResult:
    """Observed relationship between expected and actual verification status."""

    case_id: str
    category: str
    expected_accept: bool
    expected_status: VerificationStatus
    actual_status: VerificationStatus
    actual_reason_code: str
    status_matches_expected: bool
    outcome: CaseOutcome

    def to_dict(self) -> dict[str, object]:
        return {
            "case_id": self.case_id,
            "category": self.category,
            "expected_accept": self.expected_accept,
            "expected_status": self.expected_status.value,
            "actual_status": self.actual_status.value,
            "actual_reason_code": self.actual_reason_code,
            "status_matches_expected": self.status_matches_expected,
            "outcome": self.outcome.value,
        }


def classify_case_result(
    *,
    case_id: str,
    category: str,
    expected_accept: bool,
    expected_status: VerificationStatus,
    result: CitationVerificationResult,
) -> EvaluationCaseResult:
    """Classify one case where acceptance means ``EXACT_MATCH``."""
    if not isinstance(result, CitationVerificationResult):
        raise TypeError("result must be a CitationVerificationResult.")
    actual_accept = result.status is VerificationStatus.EXACT_MATCH
    if actual_accept and expected_accept:
        outcome = CaseOutcome.EXACT_MATCH_SUCCESS
    elif not actual_accept and not expected_accept:
        outcome = CaseOutcome.EXPECTED_REJECTION_SUCCESS
    elif actual_accept and not expected_accept:
        outcome = CaseOutcome.UNEXPECTED_ACCEPTANCE
    else:
        outcome = CaseOutcome.UNEXPECTED_REJECTION
    return EvaluationCaseResult(
        case_id=case_id,
        category=category,
        expected_accept=expected_accept,
        expected_status=expected_status,
        actual_status=result.status,
        actual_reason_code=result.reason_code,
        status_matches_expected=result.status is expected_status,
        outcome=outcome,
    )


@dataclass(frozen=True)
class AggregateMetrics:
    """Counts and guarded binary precision/recall for a set of cases."""

    total_cases: int
    accepted_cases: int
    rejected_cases: int
    exact_match_successes: int
    expected_rejection_successes: int
    unexpected_acceptances: int
    unexpected_rejections: int
    status_matches: int
    status_mismatches: int
    precision: float | None
    recall: float | None

    def to_dict(self) -> dict[str, object]:
        return {
            "total_cases": self.total_cases,
            "accepted_cases": self.accepted_cases,
            "rejected_cases": self.rejected_cases,
            "exact_match_successes": self.exact_match_successes,
            "expected_rejection_successes": self.expected_rejection_successes,
            "unexpected_acceptances": self.unexpected_acceptances,
            "unexpected_rejections": self.unexpected_rejections,
            "status_matches": self.status_matches,
            "status_mismatches": self.status_mismatches,
            "precision": self.precision,
            "recall": self.recall,
        }


def _ratio(numerator: int, denominator: int) -> float | None:
    if denominator == 0:
        return None
    return numerator / denominator


def _aggregate(results: Sequence[EvaluationCaseResult]) -> AggregateMetrics:
    total = len(results)
    true_positives = sum(result.outcome is CaseOutcome.EXACT_MATCH_SUCCESS for result in results)
    true_negatives = sum(
        result.outcome is CaseOutcome.EXPECTED_REJECTION_SUCCESS for result in results
    )
    false_positives = sum(result.outcome is CaseOutcome.UNEXPECTED_ACCEPTANCE for result in results)
    false_negatives = sum(result.outcome is CaseOutcome.UNEXPECTED_REJECTION for result in results)
    status_matches = sum(result.status_matches_expected for result in results)
    return AggregateMetrics(
        total_cases=total,
        accepted_cases=true_positives + false_positives,
        rejected_cases=true_negatives + false_negatives,
        exact_match_successes=true_positives,
        expected_rejection_successes=true_negatives,
        unexpected_acceptances=false_positives,
        unexpected_rejections=false_negatives,
        status_matches=status_matches,
        status_mismatches=total - status_matches,
        precision=_ratio(true_positives, true_positives + false_positives),
        recall=_ratio(true_positives, true_positives + false_negatives),
    )


@dataclass(frozen=True)
class CategoryMetrics:
    """Metrics for all cases in one dataset category."""

    category: str
    metrics: AggregateMetrics

    def to_dict(self) -> dict[str, object]:
        return {"category": self.category, **self.metrics.to_dict()}


@dataclass(frozen=True)
class EvaluationMetrics:
    """Overall metrics and per-category metrics."""

    overall: AggregateMetrics
    per_category: tuple[CategoryMetrics, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "overall": self.overall.to_dict(),
            "per_category": [item.to_dict() for item in self.per_category],
        }


def compute_metrics(results: Sequence[EvaluationCaseResult]) -> EvaluationMetrics:
    """Aggregate counts; report precision/recall as None when undefined."""
    for result in results:
        if not isinstance(result, EvaluationCaseResult):
            raise TypeError("results must contain EvaluationCaseResult instances.")
    grouped: dict[str, list[EvaluationCaseResult]] = {}
    for result in results:
        grouped.setdefault(result.category, []).append(result)
    return EvaluationMetrics(
        overall=_aggregate(list(results)),
        per_category=tuple(
            CategoryMetrics(category=category, metrics=_aggregate(grouped[category]))
            for category in sorted(grouped)
        ),
    )
