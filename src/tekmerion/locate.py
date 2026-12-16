"""Bounded exact literal location and deterministic verification workflow."""

from __future__ import annotations

import itertools
from collections.abc import Iterator
from dataclasses import dataclass

from tekmerion.citations.models import Citation
from tekmerion.citations.spans import OFFSET_CONVENTION
from tekmerion.citations.verification import VerificationStatus, verify_citation
from tekmerion.corpus import DocumentCorpus
from tekmerion.documents.hashing import encode_text_utf8
from tekmerion.documents.models import Document
from tekmerion.exceptions import DocumentValidationError, RetrievalValidationError
from tekmerion.retrieval import iter_literal_citations

__all__ = [
    "CorpusLocateHit",
    "CorpusLocateResult",
    "DEFAULT_LIMIT",
    "MAX_LIMIT",
    "LocateHit",
    "LocateResult",
    "locate_corpus",
    "locate_literal_citations",
]

DEFAULT_LIMIT = 100
MAX_LIMIT = 1000


@dataclass(frozen=True)
class LocateHit:
    """Verified or rejected candidate with only safe span/status fields."""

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
class LocateResult:
    """Bounded locate result without source text, query, or citation payloads."""

    document_content_hash: str
    offset_convention: str
    truncated: bool
    hits: tuple[LocateHit, ...]

    @property
    def returned_count(self) -> int:
        return len(self.hits)

    @property
    def all_exact(self) -> bool:
        return all(hit.status is VerificationStatus.EXACT_MATCH for hit in self.hits)

    def to_dict(self) -> dict[str, object]:
        return {
            "document_content_hash": self.document_content_hash,
            "offset_convention": self.offset_convention,
            "returned_count": self.returned_count,
            "truncated": self.truncated,
            "hits": [hit.to_dict() for hit in self.hits],
        }


@dataclass(frozen=True)
class CorpusLocateHit:
    """One verified corpus candidate identified by ordinal and content hash."""

    document_ordinal: int
    document_content_hash: str
    start: int
    end: int
    status: VerificationStatus
    reason_code: str

    def to_dict(self) -> dict[str, object]:
        return {
            "document_ordinal": self.document_ordinal,
            "document_content_hash": self.document_content_hash,
            "start": self.start,
            "end": self.end,
            "status": self.status.value,
            "reason_code": self.reason_code,
        }


@dataclass(frozen=True)
class CorpusLocateResult:
    """Bounded corpus result without query, passages, or identity metadata."""

    snapshot_id: str
    offset_convention: str
    truncated: bool
    hits: tuple[CorpusLocateHit, ...]

    @property
    def returned_count(self) -> int:
        return len(self.hits)

    @property
    def all_exact(self) -> bool:
        return all(hit.status is VerificationStatus.EXACT_MATCH for hit in self.hits)

    def to_dict(self) -> dict[str, object]:
        return {
            "snapshot_id": self.snapshot_id,
            "offset_convention": self.offset_convention,
            "returned_count": self.returned_count,
            "truncated": self.truncated,
            "hits": [hit.to_dict() for hit in self.hits],
        }


def _validate_limit(limit: object) -> int:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_LIMIT:
        raise RetrievalValidationError(f"limit must be an integer from 1 through {MAX_LIMIT}.")
    return limit


def _validate_literal_query(query: object) -> str:
    if not isinstance(query, str) or query == "":
        raise RetrievalValidationError("quote must be a non-empty string.")
    try:
        encode_text_utf8(query)
    except DocumentValidationError as exc:
        raise RetrievalValidationError(
            "quote contains a Unicode code point that cannot be represented in UTF-8."
        ) from exc
    return query


def locate_literal_citations(
    document: Document,
    query: str,
    *,
    limit: int = DEFAULT_LIMIT,
) -> LocateResult:
    """Locate and verify at most ``limit`` exact literal occurrences.

    The underlying iterator supplies candidates only. Each selected candidate
    is verified against the supplied original document with the existing
    verifier. At most ``limit + 1`` candidates are consumed to determine
    ``truncated`` without claiming a total count.

    Raises
    ------
    RetrievalValidationError
        For an invalid limit or invalid document/query input.
    """
    validated_limit = _validate_limit(limit)
    iterator = iter_literal_citations(document, query)
    candidates = list(itertools.islice(iterator, validated_limit + 1))
    truncated = len(candidates) > validated_limit
    selected = candidates[:validated_limit]

    hits: list[LocateHit] = []
    for citation in selected:
        verification = verify_citation(document, citation)
        hits.append(
            LocateHit(
                start=citation.start,
                end=citation.end,
                status=verification.status,
                reason_code=verification.reason_code,
            )
        )
    return LocateResult(
        document_content_hash=document.content_hash,
        offset_convention=OFFSET_CONVENTION,
        truncated=truncated,
        hits=tuple(hits),
    )


def _iter_corpus_candidates(
    corpus: DocumentCorpus,
    query: str,
) -> Iterator[tuple[int, Document, Citation]]:
    for ordinal, document in enumerate(corpus.documents):
        for citation in iter_literal_citations(document, query):
            yield ordinal, document, citation


def locate_corpus(
    corpus: DocumentCorpus,
    query: str,
    *,
    limit: int = DEFAULT_LIMIT,
) -> CorpusLocateResult:
    """Locate and verify bounded literal candidates across a document corpus.

    Candidates are drawn lazily in corpus order and then ascending start within
    each document. At most ``limit + 1`` candidates are consumed globally; the
    extra candidate establishes ``truncated`` without claiming a total count.
    Each returned candidate is verified against its original document.

    Raises
    ------
    RetrievalValidationError
        For an invalid corpus type, limit, or query.
    """
    if not isinstance(corpus, DocumentCorpus):
        raise RetrievalValidationError("corpus must be a DocumentCorpus instance.")
    validated_limit = _validate_limit(limit)
    validated_query = _validate_literal_query(query)
    iterator = _iter_corpus_candidates(corpus, validated_query)
    candidates = list(itertools.islice(iterator, validated_limit + 1))
    truncated = len(candidates) > validated_limit
    selected = candidates[:validated_limit]

    hits: list[CorpusLocateHit] = []
    for ordinal, document, citation in selected:
        verification = verify_citation(document, citation)
        hits.append(
            CorpusLocateHit(
                document_ordinal=ordinal,
                document_content_hash=document.content_hash,
                start=citation.start,
                end=citation.end,
                status=verification.status,
                reason_code=verification.reason_code,
            )
        )
    return CorpusLocateResult(
        snapshot_id=corpus.snapshot_id,
        offset_convention=OFFSET_CONVENTION,
        truncated=truncated,
        hits=tuple(hits),
    )
