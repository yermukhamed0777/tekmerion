"""Evaluation dataset models and reproducible verification runs."""

from __future__ import annotations

from dataclasses import dataclass

from tekmerion._validation import (
    optional_non_empty_string,
    require_bool,
    require_non_empty_string,
)
from tekmerion.citations.models import Citation
from tekmerion.citations.verification import (
    CitationVerifier,
    VerificationStatus,
)
from tekmerion.documents.models import Document
from tekmerion.evaluation.metrics import (
    EvaluationCaseResult,
    EvaluationMetrics,
    classify_case_result,
    compute_metrics,
)
from tekmerion.exceptions import EvaluationDatasetError

EVALUATION_SCHEMA_VERSION = "1.0"
EVALUATION_DATASET_KIND = "tekmerion.evaluation_dataset"
EVALUATION_REPORT_KIND = "tekmerion.evaluation_report"

_STATUS_BY_NAME = {status.name: status for status in VerificationStatus}


def coerce_verification_status(value: object) -> VerificationStatus:
    """Parse a status enum or its case-insensitive name."""
    if isinstance(value, VerificationStatus):
        return value
    if isinstance(value, str):
        try:
            return _STATUS_BY_NAME[value.strip().upper()]
        except KeyError:
            pass
    allowed = ", ".join(status.value for status in VerificationStatus)
    raise EvaluationDatasetError(f"expected_status must be one of: {allowed}.")


@dataclass(frozen=True)
class EvaluationCase:
    """One synthetic or authored evaluation case."""

    case_id: str
    category: str
    expected_accept: bool
    expected_status: VerificationStatus
    document: Document | None
    citation: object

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "case_id",
            require_non_empty_string(self.case_id, "case_id"),
        )
        object.__setattr__(
            self,
            "category",
            require_non_empty_string(self.category, "category"),
        )
        object.__setattr__(
            self,
            "expected_accept",
            require_bool(self.expected_accept, "expected_accept"),
        )
        object.__setattr__(
            self,
            "expected_status",
            coerce_verification_status(self.expected_status),
        )
        if self.document is not None and not isinstance(self.document, Document):
            raise EvaluationDatasetError("document must be a Document instance or null.")
        if self.expected_accept != (self.expected_status is VerificationStatus.EXACT_MATCH):
            raise EvaluationDatasetError(
                "expected_accept must be true exactly when expected_status is EXACT_MATCH."
            )

    def to_dict(self) -> dict[str, object]:
        citation = self.citation.to_dict() if isinstance(self.citation, Citation) else self.citation
        return {
            "case_id": self.case_id,
            "category": self.category,
            "expected_accept": self.expected_accept,
            "expected_status": self.expected_status.value,
            "document": None if self.document is None else self.document.to_dict(),
            "citation": citation,
        }


@dataclass(frozen=True)
class EvaluationDataset:
    """A named, non-empty set of evaluation cases."""

    name: str
    cases: tuple[EvaluationCase, ...]
    description: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", require_non_empty_string(self.name, "name"))
        object.__setattr__(
            self,
            "description",
            optional_non_empty_string(self.description, "description"),
        )
        try:
            cases = tuple(self.cases)
        except TypeError as exc:
            raise EvaluationDatasetError("cases must be an iterable of EvaluationCase.") from exc
        if not cases:
            raise EvaluationDatasetError("An evaluation dataset requires at least one case.")
        seen: set[str] = set()
        for case in cases:
            if not isinstance(case, EvaluationCase):
                raise EvaluationDatasetError("cases must contain EvaluationCase instances.")
            if case.case_id in seen:
                raise EvaluationDatasetError(f"Duplicate case_id {case.case_id!r}.")
            seen.add(case.case_id)
        object.__setattr__(self, "cases", cases)

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": EVALUATION_SCHEMA_VERSION,
            "kind": EVALUATION_DATASET_KIND,
            "name": self.name,
            "description": self.description,
            "cases": [case.to_dict() for case in self.cases],
        }


@dataclass(frozen=True)
class EvaluationReport:
    """Reproducible report for one verification run."""

    dataset_name: str
    dataset_description: str | None
    metrics: EvaluationMetrics
    case_results: tuple[EvaluationCaseResult, ...]
    schema_version: str = EVALUATION_SCHEMA_VERSION
    kind: str = EVALUATION_REPORT_KIND

    @property
    def all_cases_as_expected(self) -> bool:
        """Whether every case matched its expected status and acceptance outcome."""
        return all(
            result.status_matches_expected and result.outcome.is_success
            for result in self.case_results
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "kind": self.kind,
            "dataset": {
                "name": self.dataset_name,
                "description": self.dataset_description,
                "case_count": len(self.case_results),
            },
            "all_cases_as_expected": self.all_cases_as_expected,
            "metrics": self.metrics.to_dict(),
            "results": [result.to_dict() for result in self.case_results],
        }


def run_evaluation(
    dataset: EvaluationDataset,
    *,
    verifier: CitationVerifier | None = None,
) -> EvaluationReport:
    """Run the deterministic verifier over every case in dataset order."""
    if not isinstance(dataset, EvaluationDataset):
        raise TypeError("dataset must be an EvaluationDataset instance.")
    active_verifier = verifier if verifier is not None else CitationVerifier()
    results: list[EvaluationCaseResult] = []
    for case in dataset.cases:
        verification = active_verifier.verify(
            document=case.document,
            citation=case.citation,
        )
        results.append(
            classify_case_result(
                case_id=case.case_id,
                category=case.category,
                expected_accept=case.expected_accept,
                expected_status=case.expected_status,
                result=verification,
            )
        )
    return EvaluationReport(
        dataset_name=dataset.name,
        dataset_description=dataset.description,
        metrics=compute_metrics(results),
        case_results=tuple(results),
    )
