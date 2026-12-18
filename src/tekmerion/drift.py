"""Deterministic citation-offset drift checks between two corpus documents."""

from __future__ import annotations

import itertools
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from tekmerion.batch import MAX_BATCH_ITEMS, CitationBatch, CitationBatchItem
from tekmerion.citations.models import Citation
from tekmerion.citations.verification import VerificationStatus, verify_citation
from tekmerion.corpus import DocumentCorpus
from tekmerion.exceptions import RetrievalValidationError
from tekmerion.retrieval import iter_literal_citations

DRIFT_OUTCOMES = ("unchanged", "moved", "ambiguous", "absent")
DRIFT_BATCH_COUNT_KEYS = (
    "unchanged",
    "moved",
    "ambiguous",
    "absent",
    "source_failed",
)
DriftOutcome = Literal["unchanged", "moved", "ambiguous", "absent"]

__all__ = [
    "DRIFT_BATCH_COUNT_KEYS",
    "DRIFT_OUTCOMES",
    "CitationDriftBatchItemResult",
    "CitationDriftBatchResult",
    "CitationDriftResult",
    "DriftMatch",
    "DriftOutcome",
    "check_citation_drift",
    "check_citation_drift_batch",
]


@dataclass(frozen=True)
class DriftMatch:
    """One displayed target match with its independent verification result."""

    start: int
    end: int
    status: VerificationStatus
    reason_code: str

    def to_dict(self) -> dict[str, object]:
        return {
            "start": self.start,
            "end": self.end,
            "status": self.status.value,
            "reason_code": self.reason_code,
        }


@dataclass(frozen=True)
class CitationDriftResult:
    """Safe citation drift result without text, quotes, IDs, or labels."""

    snapshot_id: str
    source_ordinal: int
    target_ordinal: int
    source_status: VerificationStatus
    source_reason_code: str
    drift: DriftOutcome | None
    ambiguous_lower_bound: bool
    target_matches: tuple[DriftMatch, ...]

    @property
    def source_verified(self) -> bool:
        return self.source_status is VerificationStatus.EXACT_MATCH

    @property
    def unchanged(self) -> bool:
        return self.source_verified and self.drift == "unchanged"

    def to_dict(self) -> dict[str, object]:
        return {
            "snapshot_id": self.snapshot_id,
            "source_ordinal": self.source_ordinal,
            "target_ordinal": self.target_ordinal,
            "source_verified": self.source_verified,
            "source_status": self.source_status.value,
            "source_reason_code": self.source_reason_code,
            "drift": self.drift,
            "ambiguous_lower_bound": self.ambiguous_lower_bound,
            "target_matches": [match.to_dict() for match in self.target_matches],
        }


@dataclass(frozen=True)
class CitationDriftBatchItemResult:
    """Safe ordered per-item source verification and drift result."""

    index: int
    source_ordinal: int
    target_ordinal: int
    source_status: VerificationStatus
    source_reason_code: str
    drift: DriftOutcome | None
    ambiguous_lower_bound: bool
    target_matches: tuple[DriftMatch, ...]

    @property
    def source_verified(self) -> bool:
        return self.source_status is VerificationStatus.EXACT_MATCH

    def to_dict(self) -> dict[str, object]:
        return {
            "index": self.index,
            "source_ordinal": self.source_ordinal,
            "target_ordinal": self.target_ordinal,
            "source_verified": self.source_verified,
            "source_status": self.source_status.value,
            "source_reason_code": self.source_reason_code,
            "drift": self.drift,
            "ambiguous_lower_bound": self.ambiguous_lower_bound,
            "target_matches": [match.to_dict() for match in self.target_matches],
        }


@dataclass(frozen=True)
class CitationDriftBatchResult:
    """Safe batch drift counts and ordered item results."""

    snapshot_id: str
    source_ordinal: int
    target_ordinal: int
    counts: Mapping[str, int]
    items: tuple[CitationDriftBatchItemResult, ...]

    @property
    def total(self) -> int:
        return len(self.items)

    @property
    def all_unchanged(self) -> bool:
        return all(item.source_verified and item.drift == "unchanged" for item in self.items)

    def to_dict(self) -> dict[str, object]:
        return {
            "snapshot_id": self.snapshot_id,
            "source_ordinal": self.source_ordinal,
            "target_ordinal": self.target_ordinal,
            "total": self.total,
            "counts": {key: int(self.counts.get(key, 0)) for key in DRIFT_BATCH_COUNT_KEYS},
            "all_unchanged": self.all_unchanged,
            "items": [item.to_dict() for item in self.items],
        }


def _validate_ordinal(
    corpus: DocumentCorpus,
    ordinal: object,
    name: str,
) -> int:
    if isinstance(ordinal, bool) or not isinstance(ordinal, int):
        raise RetrievalValidationError(f"{name} must be a zero-based integer.")
    if not 0 <= ordinal < len(corpus.documents):
        raise RetrievalValidationError(f"{name} is outside the supplied corpus.")
    return ordinal


def _citation_quote(citation: object) -> str:
    if isinstance(citation, Citation):
        return citation.quote
    if isinstance(citation, Mapping):
        quote = citation.get("quote")
        if isinstance(quote, str) and quote:
            return quote
    raise RetrievalValidationError("citation quote is unavailable for target search.")


def check_citation_drift(
    corpus: DocumentCorpus,
    citation: object,
    *,
    source_ordinal: int,
    target_ordinal: int,
    expected_snapshot_id: str,
) -> CitationDriftResult:
    """Check unchanged/moved/ambiguous/absent offsets for a verified citation."""
    if not isinstance(corpus, DocumentCorpus):
        raise RetrievalValidationError("corpus must be a DocumentCorpus instance.")
    if not isinstance(expected_snapshot_id, str) or expected_snapshot_id != corpus.snapshot_id:
        raise RetrievalValidationError("expected snapshot does not match the supplied corpus.")
    validated_source = _validate_ordinal(corpus, source_ordinal, "source_ordinal")
    validated_target = _validate_ordinal(corpus, target_ordinal, "target_ordinal")
    if validated_source == validated_target:
        raise RetrievalValidationError("source_ordinal and target_ordinal must be distinct.")
    source_document = corpus.documents[validated_source]
    target_document = corpus.documents[validated_target]
    if source_document.document_id != target_document.document_id:
        raise RetrievalValidationError(
            "source and target documents must have the same document_id."
        )
    if source_document.version_id == target_document.version_id:
        raise RetrievalValidationError(
            "source and target documents must have distinct version labels."
        )

    source_verification = verify_citation(source_document, citation)
    if source_verification.status is not VerificationStatus.EXACT_MATCH:
        return CitationDriftResult(
            snapshot_id=corpus.snapshot_id,
            source_ordinal=validated_source,
            target_ordinal=validated_target,
            source_status=source_verification.status,
            source_reason_code=source_verification.reason_code,
            drift=None,
            ambiguous_lower_bound=False,
            target_matches=(),
        )
    if source_verification.start is None or source_verification.end is None:
        raise RetrievalValidationError("source verification did not provide original offsets.")
    quote = _citation_quote(citation)
    target_candidates = list(itertools.islice(iter_literal_citations(target_document, quote), 2))
    target_matches: list[DriftMatch] = []
    for candidate in target_candidates:
        verification = verify_citation(target_document, candidate)
        target_matches.append(
            DriftMatch(
                start=candidate.start,
                end=candidate.end,
                status=verification.status,
                reason_code=verification.reason_code,
            )
        )

    if not target_candidates:
        drift: DriftOutcome = "absent"
        ambiguous_lower_bound = False
    elif len(target_candidates) > 1:
        drift = "ambiguous"
        ambiguous_lower_bound = True
    else:
        candidate = target_candidates[0]
        if (
            candidate.start == source_verification.start
            and candidate.end == source_verification.end
        ):
            drift = "unchanged"
        else:
            drift = "moved"
        ambiguous_lower_bound = False
    return CitationDriftResult(
        snapshot_id=corpus.snapshot_id,
        source_ordinal=validated_source,
        target_ordinal=validated_target,
        source_status=source_verification.status,
        source_reason_code=source_verification.reason_code,
        drift=drift,
        ambiguous_lower_bound=ambiguous_lower_bound,
        target_matches=tuple(target_matches),
    )


def check_citation_drift_batch(
    corpus: DocumentCorpus,
    batch: CitationBatch,
    *,
    target_ordinal: object,
) -> CitationDriftBatchResult:
    """Check a supplied citation batch against one explicit target revision."""
    if not isinstance(corpus, DocumentCorpus):
        raise RetrievalValidationError("corpus must be a DocumentCorpus instance.")
    if not isinstance(batch, CitationBatch):
        raise RetrievalValidationError("batch must be a CitationBatch instance.")
    if batch.snapshot_id != corpus.snapshot_id:
        raise RetrievalValidationError(
            "citation batch snapshot does not match the supplied corpus."
        )
    if not 1 <= len(batch.items) <= MAX_BATCH_ITEMS:
        raise RetrievalValidationError(
            f"citation batch must contain 1 through {MAX_BATCH_ITEMS} items."
        )

    source_ordinal: int | None = None
    for item in batch.items:
        if not isinstance(item, CitationBatchItem):
            raise RetrievalValidationError(
                "citation batch items must be CitationBatchItem instances."
            )
        ordinal = item.document_ordinal
        if (
            isinstance(ordinal, bool)
            or not isinstance(ordinal, int)
            or not 0 <= ordinal < len(corpus.documents)
        ):
            raise RetrievalValidationError(
                "citation batch document_ordinal is outside the supplied corpus."
            )
        if source_ordinal is None:
            source_ordinal = ordinal
        elif ordinal != source_ordinal:
            raise RetrievalValidationError(
                "citation batch must use one common source ordinal for drift auditing."
            )
    if source_ordinal is None:
        raise RetrievalValidationError(
            f"citation batch must contain 1 through {MAX_BATCH_ITEMS} items."
        )
    validated_target = _validate_ordinal(corpus, target_ordinal, "target_ordinal")
    if validated_target == source_ordinal:
        raise RetrievalValidationError("source_ordinal and target_ordinal must be distinct.")
    source_document = corpus.documents[source_ordinal]
    target_document = corpus.documents[validated_target]
    if source_document.document_id != target_document.document_id:
        raise RetrievalValidationError(
            "source and target documents must have the same document_id."
        )
    if source_document.version_id == target_document.version_id:
        raise RetrievalValidationError(
            "source and target documents must have distinct version labels."
        )

    counts = {key: 0 for key in DRIFT_BATCH_COUNT_KEYS}
    items: list[CitationDriftBatchItemResult] = []
    for index, item in enumerate(batch.items):
        result = check_citation_drift(
            corpus,
            item.citation,
            source_ordinal=source_ordinal,
            target_ordinal=validated_target,
            expected_snapshot_id=batch.snapshot_id,
        )
        if result.source_verified:
            if result.drift is None:
                raise RetrievalValidationError(
                    "source verification did not produce a drift outcome."
                )
            counts[result.drift] += 1
        else:
            counts["source_failed"] += 1
        items.append(
            CitationDriftBatchItemResult(
                index=index,
                source_ordinal=source_ordinal,
                target_ordinal=validated_target,
                source_status=result.source_status,
                source_reason_code=result.source_reason_code,
                drift=result.drift,
                ambiguous_lower_bound=result.ambiguous_lower_bound,
                target_matches=result.target_matches,
            )
        )
    return CitationDriftBatchResult(
        snapshot_id=corpus.snapshot_id,
        source_ordinal=source_ordinal,
        target_ordinal=validated_target,
        counts=MappingProxyType(counts),
        items=tuple(items),
    )
