"""Bounded verification of supplied citation records against a corpus."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from tekmerion.citations.verification import VerificationStatus, verify_citation
from tekmerion.corpus import DocumentCorpus
from tekmerion.exceptions import RetrievalValidationError

CITATION_BATCH_KIND = "tekmerion.citation_batch"
CITATION_BATCH_SCHEMA_VERSION = "1.0"
MAX_BATCH_ITEMS = 1000

__all__ = [
    "CITATION_BATCH_KIND",
    "CITATION_BATCH_SCHEMA_VERSION",
    "MAX_BATCH_ITEMS",
    "CitationBatch",
    "CitationBatchItem",
    "CitationBatchItemResult",
    "CitationBatchResult",
    "verify_citation_batch",
]


@dataclass(frozen=True)
class CitationBatchItem:
    """One supplied citation attached to an explicit corpus ordinal."""

    document_ordinal: int
    citation: object


@dataclass(frozen=True)
class CitationBatch:
    """Versioned supplied-citation batch tied to an exact corpus snapshot."""

    snapshot_id: str
    items: tuple[CitationBatchItem, ...]
    schema_version: str = field(default=CITATION_BATCH_SCHEMA_VERSION, init=False)
    kind: str = field(default=CITATION_BATCH_KIND, init=False)


@dataclass(frozen=True)
class CitationBatchItemResult:
    """Safe ordered per-item verification outcome."""

    index: int
    document_ordinal: int
    status: VerificationStatus
    reason_code: str

    def to_dict(self) -> dict[str, object]:
        return {
            "index": self.index,
            "document_ordinal": self.document_ordinal,
            "status": self.status.value,
            "reason_code": self.reason_code,
        }


@dataclass(frozen=True)
class CitationBatchResult:
    """Safe batch summary and ordered item outcomes."""

    snapshot_id: str
    counts: Mapping[str, int]
    items: tuple[CitationBatchItemResult, ...]

    @property
    def total(self) -> int:
        return len(self.items)

    @property
    def all_exact(self) -> bool:
        return all(item.status is VerificationStatus.EXACT_MATCH for item in self.items)

    def to_dict(self) -> dict[str, object]:
        return {
            "snapshot_id": self.snapshot_id,
            "total": self.total,
            "counts": {
                status.value: int(self.counts.get(status.value, 0)) for status in VerificationStatus
            },
            "all_exact": self.all_exact,
            "items": [item.to_dict() for item in self.items],
        }


def verify_citation_batch(
    corpus: DocumentCorpus,
    batch: CitationBatch,
) -> CitationBatchResult:
    """Verify supplied citations against the exact corpus snapshot in order."""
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

    counts = {status.value: 0 for status in VerificationStatus}
    results: list[CitationBatchItemResult] = []
    for index, item in enumerate(batch.items):
        document = corpus.documents[item.document_ordinal]
        verification = verify_citation(document, item.citation)
        counts[verification.status.value] += 1
        results.append(
            CitationBatchItemResult(
                index=index,
                document_ordinal=item.document_ordinal,
                status=verification.status,
                reason_code=verification.reason_code,
            )
        )
    return CitationBatchResult(
        snapshot_id=corpus.snapshot_id,
        counts=MappingProxyType(counts),
        items=tuple(results),
    )
