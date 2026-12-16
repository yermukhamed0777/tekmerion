"""Tests for deterministic evaluation metrics."""

from __future__ import annotations

import pytest

from tekmerion import CitationVerificationResult, VerificationStatus
from tekmerion.evaluation.metrics import (
    CaseOutcome,
    classify_case_result,
    compute_metrics,
)


def verification(
    status: VerificationStatus, reason: str = "test_reason"
) -> CitationVerificationResult:
    return CitationVerificationResult(status=status, reason_code=reason, message="test")


def case_result(
    case_id: str,
    category: str,
    expected_status: VerificationStatus,
    actual_status: VerificationStatus,
):
    return classify_case_result(
        case_id=case_id,
        category=category,
        expected_accept=expected_status is VerificationStatus.EXACT_MATCH,
        expected_status=expected_status,
        result=verification(actual_status),
    )


def test_case_outcome_classification() -> None:
    exact = case_result("a", "cat", VerificationStatus.EXACT_MATCH, VerificationStatus.EXACT_MATCH)
    rejected = case_result(
        "b",
        "cat",
        VerificationStatus.QUOTE_MISMATCH,
        VerificationStatus.QUOTE_MISMATCH,
    )
    false_accept = case_result(
        "c",
        "cat",
        VerificationStatus.QUOTE_MISMATCH,
        VerificationStatus.EXACT_MATCH,
    )
    false_reject = case_result(
        "d",
        "cat",
        VerificationStatus.EXACT_MATCH,
        VerificationStatus.DOCUMENT_NOT_FOUND,
    )
    assert exact.outcome is CaseOutcome.EXACT_MATCH_SUCCESS
    assert rejected.outcome is CaseOutcome.EXPECTED_REJECTION_SUCCESS
    assert false_accept.outcome is CaseOutcome.UNEXPECTED_ACCEPTANCE
    assert false_reject.outcome is CaseOutcome.UNEXPECTED_REJECTION
    assert exact.status_matches_expected is True
    assert false_reject.status_matches_expected is False
    assert exact.actual_reason_code == "test_reason"
    assert exact.to_dict()["actual_status"] == "EXACT_MATCH"


def test_case_outcome_success_flags() -> None:
    assert CaseOutcome.EXACT_MATCH_SUCCESS.is_success is True
    assert CaseOutcome.EXPECTED_REJECTION_SUCCESS.is_success is True
    assert CaseOutcome.UNEXPECTED_ACCEPTANCE.is_success is False
    assert CaseOutcome.UNEXPECTED_REJECTION.is_success is False


def test_classify_rejects_wrong_result_type() -> None:
    with pytest.raises(TypeError):
        classify_case_result(
            case_id="a",
            category="cat",
            expected_accept=True,
            expected_status=VerificationStatus.EXACT_MATCH,
            result="not-a-result",  # type: ignore[arg-type]
        )


def test_metrics_counts_precision_recall_and_categories() -> None:
    results = [
        case_result("a", "alpha", VerificationStatus.EXACT_MATCH, VerificationStatus.EXACT_MATCH),
        case_result("b", "alpha", VerificationStatus.EXACT_MATCH, VerificationStatus.EXACT_MATCH),
        case_result(
            "c", "beta", VerificationStatus.QUOTE_MISMATCH, VerificationStatus.QUOTE_MISMATCH
        ),
        case_result(
            "d", "alpha", VerificationStatus.QUOTE_MISMATCH, VerificationStatus.EXACT_MATCH
        ),
        case_result(
            "e",
            "gamma",
            VerificationStatus.EXACT_MATCH,
            VerificationStatus.DOCUMENT_NOT_FOUND,
        ),
    ]
    metrics = compute_metrics(results)
    overall = metrics.overall
    assert overall.total_cases == 5
    assert overall.accepted_cases == 3
    assert overall.rejected_cases == 2
    assert overall.exact_match_successes == 2
    assert overall.expected_rejection_successes == 1
    assert overall.unexpected_acceptances == 1
    assert overall.unexpected_rejections == 1
    assert overall.status_matches == 3
    assert overall.status_mismatches == 2
    assert overall.precision == pytest.approx(2 / 3)
    assert overall.recall == pytest.approx(2 / 3)
    assert [category.category for category in metrics.per_category] == [
        "alpha",
        "beta",
        "gamma",
    ]
    by_category = {item.category: item.metrics for item in metrics.per_category}
    assert by_category["alpha"].precision == pytest.approx(2 / 3)
    assert by_category["alpha"].recall == 1.0
    assert by_category["beta"].precision is None
    assert by_category["beta"].recall is None
    assert by_category["gamma"].precision is None
    assert by_category["gamma"].recall == 0.0


def test_metrics_status_mismatch_with_correct_acceptance_classification() -> None:
    mismatched = case_result(
        "a",
        "cat",
        VerificationStatus.VERSION_MISMATCH,
        VerificationStatus.DOCUMENT_NOT_FOUND,
    )
    metrics = compute_metrics([mismatched])
    assert mismatched.outcome is CaseOutcome.EXPECTED_REJECTION_SUCCESS
    assert metrics.overall.expected_rejection_successes == 1
    assert metrics.overall.status_matches == 0
    assert metrics.overall.status_mismatches == 1
    assert metrics.overall.precision is None
    assert metrics.overall.recall is None


def test_metrics_empty_results_have_undefined_ratios() -> None:
    metrics = compute_metrics([])
    assert metrics.overall.total_cases == 0
    assert metrics.overall.precision is None
    assert metrics.overall.recall is None
    assert metrics.per_category == ()


def test_metrics_to_dict_shape() -> None:
    result = case_result(
        "a",
        "cat",
        VerificationStatus.EXACT_MATCH,
        VerificationStatus.EXACT_MATCH,
    )
    payload = compute_metrics([result]).to_dict()
    assert payload["overall"]["total_cases"] == 1
    assert payload["overall"]["precision"] == 1.0
    assert payload["per_category"][0]["category"] == "cat"
    assert payload["per_category"][0]["exact_match_successes"] == 1


def test_compute_metrics_rejects_non_results() -> None:
    with pytest.raises(TypeError):
        compute_metrics(["not-a-result"])  # type: ignore[list-item]
