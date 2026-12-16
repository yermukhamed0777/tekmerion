"""Tests for evaluation case/dataset models and report generation."""

from __future__ import annotations

import pytest

from tekmerion import (
    Citation,
    Document,
    EvaluationCase,
    EvaluationDataset,
    VerificationStatus,
    run_evaluation,
)
from tekmerion.exceptions import EvaluationDatasetError, ValidationError


def make_document() -> Document:
    return Document(document_id="doc-1", text="Water freezes at 0°C.")


def make_citation(document: Document) -> Citation:
    return Citation(
        document_id=document.document_id,
        document_hash=document.content_hash,
        start=0,
        end=5,
        quote="Water",
    )


def test_evaluation_case_and_dataset_serialization() -> None:
    document = make_document()
    case = EvaluationCase(
        case_id="case-1",
        category="exact",
        expected_accept=True,
        expected_status=VerificationStatus.EXACT_MATCH,
        document=document,
        citation=make_citation(document),
    )
    dataset = EvaluationDataset(
        name="Tiny dataset",
        description="For tests.",
        cases=(case,),
    )
    payload = dataset.to_dict()
    assert payload["schema_version"] == "1.0"
    assert payload["kind"] == "tekmerion.evaluation_dataset"
    assert payload["name"] == "Tiny dataset"
    assert payload["cases"][0]["case_id"] == "case-1"
    assert payload["cases"][0]["citation"]["quote"] == "Water"
    assert payload["cases"][0]["document"]["content_hash"] == document.content_hash


def test_dataset_allows_optional_description_and_raw_malformed_citation() -> None:
    dataset = EvaluationDataset(
        name="Raw citation",
        cases=(
            EvaluationCase(
                case_id="case-1",
                category="malformed",
                expected_accept=False,
                expected_status=VerificationStatus.MALFORMED_CITATION,
                document=None,
                citation="not-an-object",
            ),
        ),
    )
    assert dataset.description is None
    assert dataset.to_dict()["cases"][0]["citation"] == "not-an-object"


@pytest.mark.parametrize(
    ("expected_accept", "expected_status"),
    [
        (True, VerificationStatus.QUOTE_MISMATCH),
        (False, VerificationStatus.EXACT_MATCH),
    ],
)
def test_evaluation_case_requires_acceptance_status_consistency(
    expected_accept: bool, expected_status: VerificationStatus
) -> None:
    with pytest.raises(EvaluationDatasetError, match="expected_accept"):
        EvaluationCase(
            case_id="case-1",
            category="cat",
            expected_accept=expected_accept,
            expected_status=expected_status,
            document=None,
            citation=None,
        )


def test_evaluation_case_coerces_status_string() -> None:
    case = EvaluationCase(
        case_id="case-1",
        category="cat",
        expected_accept=False,
        expected_status="quote_mismatch",  # type: ignore[arg-type]
        document=None,
        citation=None,
    )
    assert case.expected_status is VerificationStatus.QUOTE_MISMATCH


@pytest.mark.parametrize(
    "kwargs",
    [
        {
            "case_id": "",
            "category": "cat",
            "expected_accept": False,
            "expected_status": VerificationStatus.QUOTE_MISMATCH,
        },
        {
            "case_id": "c",
            "category": "",
            "expected_accept": False,
            "expected_status": VerificationStatus.QUOTE_MISMATCH,
        },
        {
            "case_id": "c",
            "category": "cat",
            "expected_accept": 1,
            "expected_status": VerificationStatus.QUOTE_MISMATCH,
        },
        {
            "case_id": "c",
            "category": "cat",
            "expected_accept": False,
            "expected_status": "not-a-status",
        },
        {
            "case_id": "c",
            "category": "cat",
            "expected_accept": False,
            "expected_status": VerificationStatus.QUOTE_MISMATCH,
            "document": "bad",
        },
    ],
)
def test_evaluation_case_rejects_invalid_fields(kwargs: dict[str, object]) -> None:
    defaults: dict[str, object] = {
        "case_id": "c",
        "category": "cat",
        "expected_accept": False,
        "expected_status": VerificationStatus.QUOTE_MISMATCH,
        "document": None,
        "citation": None,
    }
    defaults.update(kwargs)
    with pytest.raises((EvaluationDatasetError, ValidationError)):
        EvaluationCase(**defaults)  # type: ignore[arg-type]


def test_dataset_requires_nonempty_unique_cases() -> None:
    with pytest.raises(EvaluationDatasetError, match="at least one case"):
        EvaluationDataset(name="Empty", cases=())
    case = EvaluationCase(
        case_id="dup",
        category="cat",
        expected_accept=False,
        expected_status=VerificationStatus.QUOTE_MISMATCH,
        document=None,
        citation=None,
    )
    with pytest.raises(EvaluationDatasetError, match="Duplicate case_id"):
        EvaluationDataset(name="Duplicate", cases=(case, case))
    with pytest.raises(EvaluationDatasetError, match="EvaluationCase instances"):
        EvaluationDataset(name="Bad", cases=("not-a-case",))  # type: ignore[arg-type]
    with pytest.raises(EvaluationDatasetError, match="iterable"):
        EvaluationDataset(name="Bad", cases=5)  # type: ignore[arg-type]


def test_dataset_rejects_invalid_name_description_and_type() -> None:
    with pytest.raises(ValidationError):
        EvaluationDataset(name="", cases=())  # type: ignore[arg-type]
    case = EvaluationCase(
        case_id="c",
        category="cat",
        expected_accept=False,
        expected_status=VerificationStatus.QUOTE_MISMATCH,
        document=None,
        citation=None,
    )
    with pytest.raises(ValidationError):
        EvaluationDataset(name="Name", description="", cases=(case,))


def test_run_evaluation_reports_matching_case() -> None:
    document = make_document()
    citation = make_citation(document)
    dataset = EvaluationDataset(
        name="One case",
        cases=(
            EvaluationCase(
                case_id="exact",
                category="exact",
                expected_accept=True,
                expected_status=VerificationStatus.EXACT_MATCH,
                document=document,
                citation=citation,
            ),
        ),
    )
    report = run_evaluation(dataset)
    assert report.all_cases_as_expected is True
    assert report.case_results[0].actual_status is VerificationStatus.EXACT_MATCH
    assert report.metrics.overall.exact_match_successes == 1
    payload = report.to_dict()
    assert payload["kind"] == "tekmerion.evaluation_report"
    assert payload["all_cases_as_expected"] is True
    assert payload["results"][0]["case_id"] == "exact"


def test_run_evaluation_flags_unexpected_acceptance() -> None:
    document = make_document()
    dataset = EvaluationDataset(
        name="Wrong expectation",
        cases=(
            EvaluationCase(
                case_id="exact-but-expected-reject",
                category="intentional-test-mismatch",
                expected_accept=False,
                expected_status=VerificationStatus.DOCUMENT_NOT_FOUND,
                document=document,
                citation=make_citation(document),
            ),
        ),
    )
    report = run_evaluation(dataset)
    assert report.all_cases_as_expected is False
    assert report.metrics.overall.unexpected_acceptances == 1
    assert report.metrics.overall.precision == 0.0
    assert report.metrics.overall.recall is None
    assert report.case_results[0].status_matches_expected is False


def test_run_evaluation_flags_status_mismatch_with_same_rejection_outcome() -> None:
    case = EvaluationCase(
        case_id="version-expected",
        category="cat",
        expected_accept=False,
        expected_status=VerificationStatus.VERSION_MISMATCH,
        document=None,
        citation=None,
    )
    report = run_evaluation(EvaluationDataset(name="Status mismatch", cases=(case,)))
    assert report.all_cases_as_expected is False
    assert report.metrics.overall.expected_rejection_successes == 1
    assert report.metrics.overall.status_mismatches == 1


def test_run_evaluation_handles_malformed_raw_citation() -> None:
    case = EvaluationCase(
        case_id="malformed",
        category="malformed",
        expected_accept=False,
        expected_status=VerificationStatus.MALFORMED_CITATION,
        document=None,
        citation="not-an-object",
    )
    report = run_evaluation(EvaluationDataset(name="Malformed", cases=(case,)))
    assert report.all_cases_as_expected is True
    assert report.case_results[0].actual_status is VerificationStatus.MALFORMED_CITATION


def test_run_evaluation_rejects_wrong_dataset_type() -> None:
    with pytest.raises(TypeError):
        run_evaluation("not-a-dataset")  # type: ignore[arg-type]
