"""Versioned bounded corpus-search reports and local replay verification."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from tekmerion.citations.spans import span_issue
from tekmerion.citations.verification import VerificationStatus, verify_citation
from tekmerion.corpus import DocumentCorpus
from tekmerion.exceptions import RetrievalValidationError, SerializationError
from tekmerion.locate import MAX_LIMIT, CorpusLocateHit, CorpusLocateResult, locate_corpus

CORPUS_REPORT_KIND = "tekmerion.corpus_report"
CORPUS_REPORT_SCHEMA_VERSION = "1.0"
CORPUS_REPORT_ALGORITHM = "tekmerion.locate_corpus"
CORPUS_REPORT_ALGORITHM_VERSION = "1.0"

ALLOWED_REPORT_REASON_CODES: dict[VerificationStatus, frozenset[str]] = {
    VerificationStatus.EXACT_MATCH: frozenset({"exact_source_match"}),
    VerificationStatus.DOCUMENT_NOT_FOUND: frozenset(
        {"document_not_available", "document_id_mismatch"}
    ),
    VerificationStatus.VERSION_MISMATCH: frozenset(
        {"document_hash_mismatch", "document_version_mismatch"}
    ),
    VerificationStatus.INVALID_SPAN: frozenset(
        {
            "negative_start",
            "negative_end",
            "reversed_span",
            "out_of_range",
            "zero_length_span",
        }
    ),
    VerificationStatus.QUOTE_MISMATCH: frozenset({"quoted_text_differs_from_source"}),
    VerificationStatus.MALFORMED_CITATION: frozenset(
        {
            "citation_not_object",
            "unknown_field",
            "missing_field",
            "invalid_document_id",
            "invalid_citation_id",
            "invalid_document_version",
            "invalid_document_hash_format",
            "offsets_not_integers",
            "quote_not_string",
            "empty_quote",
        }
    ),
}


@dataclass(frozen=True)
class CorpusLocateReport:
    """Versioned report containing only a bounded corpus result's safe fields."""

    algorithm: str
    algorithm_version: str
    requested_limit: int
    snapshot_id: str
    offset_convention: str
    returned_count: int
    truncated: bool
    hits: tuple[CorpusLocateHit, ...]
    schema_version: str = field(default=CORPUS_REPORT_SCHEMA_VERSION, init=False)
    kind: str = field(default=CORPUS_REPORT_KIND, init=False)

    @classmethod
    def from_result(
        cls,
        result: CorpusLocateResult,
        *,
        requested_limit: int,
    ) -> CorpusLocateReport:
        if not isinstance(result, CorpusLocateResult):
            raise SerializationError("result must be a CorpusLocateResult instance.")
        if (
            isinstance(requested_limit, bool)
            or not isinstance(requested_limit, int)
            or not 1 <= requested_limit <= MAX_LIMIT
        ):
            raise SerializationError(
                f"requested_limit must be an integer from 1 through {MAX_LIMIT}."
            )
        return cls(
            algorithm=CORPUS_REPORT_ALGORITHM,
            algorithm_version=CORPUS_REPORT_ALGORITHM_VERSION,
            requested_limit=requested_limit,
            snapshot_id=result.snapshot_id,
            offset_convention=result.offset_convention,
            returned_count=result.returned_count,
            truncated=result.truncated,
            hits=result.hits,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "kind": self.kind,
            "algorithm": self.algorithm,
            "algorithm_version": self.algorithm_version,
            "requested_limit": self.requested_limit,
            "snapshot_id": self.snapshot_id,
            "offset_convention": self.offset_convention,
            "returned_count": self.returned_count,
            "truncated": self.truncated,
            "hits": [hit.to_dict() for hit in self.hits],
        }

    def to_json(self, *, indent: int | None = 2) -> str:
        """Serialize deterministically to UTF-8 text with a trailing newline."""
        try:
            text = (
                json.dumps(
                    self.to_dict(),
                    indent=indent,
                    ensure_ascii=False,
                    allow_nan=False,
                )
                + "\n"
            )
            text.encode("utf-8")
            return text
        except (TypeError, ValueError, OverflowError) as exc:
            raise SerializationError(
                "Could not serialize corpus report as finite UTF-8 JSON."
            ) from exc

    def to_bytes(self) -> bytes:
        return self.to_json().encode("utf-8")


@dataclass(frozen=True)
class CorpusReportReplay:
    """Safe replay comparison result, without query, text, or report paths."""

    matched: bool
    snapshot_matched: bool
    hits_verified: bool
    differences: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "matched": self.matched,
            "snapshot_matched": self.snapshot_matched,
            "hits_verified": self.hits_verified,
            "differences": list(self.differences),
        }


def _add_difference(differences: list[str], value: str) -> None:
    if value not in differences:
        differences.append(value)


def _compare_hit_fields(
    differences: list[str],
    index: int,
    reported: CorpusLocateHit,
    expected: CorpusLocateHit,
) -> None:
    if reported.document_ordinal != expected.document_ordinal:
        _add_difference(differences, f"hits[{index}].document_ordinal")
    if reported.document_content_hash != expected.document_content_hash:
        _add_difference(differences, f"hits[{index}].document_content_hash")
    if reported.start != expected.start:
        _add_difference(differences, f"hits[{index}].start")
    if reported.end != expected.end:
        _add_difference(differences, f"hits[{index}].end")
    if reported.status is not expected.status:
        _add_difference(differences, f"hits[{index}].status")
    if reported.reason_code != expected.reason_code:
        _add_difference(differences, f"hits[{index}].reason_code")


def replay_corpus_report(
    report: CorpusLocateReport,
    corpus: DocumentCorpus,
    query: str,
) -> CorpusReportReplay:
    """Recompute and verify a report from local corpus and query inputs."""
    if not isinstance(report, CorpusLocateReport):
        raise RetrievalValidationError("report must be a CorpusLocateReport instance.")
    if not isinstance(corpus, DocumentCorpus):
        raise RetrievalValidationError("corpus must be a DocumentCorpus instance.")
    expected = locate_corpus(corpus, query, limit=report.requested_limit)
    snapshot_matched = report.snapshot_id == corpus.snapshot_id
    differences: list[str] = []
    if report.snapshot_id != expected.snapshot_id:
        _add_difference(differences, "snapshot_id")
    if report.offset_convention != expected.offset_convention:
        _add_difference(differences, "offset_convention")
    if report.returned_count != expected.returned_count:
        _add_difference(differences, "returned_count")
    if report.truncated != expected.truncated:
        _add_difference(differences, "truncated")
    if len(report.hits) != len(expected.hits):
        _add_difference(differences, "hits")
    else:
        for index, (reported, expected_hit) in enumerate(
            zip(report.hits, expected.hits, strict=True)
        ):
            _compare_hit_fields(differences, index, reported, expected_hit)

    hits_verified = True
    for index, hit in enumerate(report.hits):
        if hit.document_ordinal >= len(corpus.documents):
            _add_difference(differences, f"hits[{index}].document_ordinal")
            hits_verified = False
            continue
        document = corpus.documents[hit.document_ordinal]
        if hit.document_content_hash != document.content_hash:
            _add_difference(differences, f"hits[{index}].document_content_hash")
            hits_verified = False
        if span_issue(hit.start, hit.end, len(document.text)) is not None:
            _add_difference(differences, f"hits[{index}].span")
            hits_verified = False
            continue
        if document.text[hit.start : hit.end] != query:
            _add_difference(differences, f"hits[{index}].span")
            hits_verified = False
        verification = verify_citation(
            document,
            {
                "document_id": document.document_id,
                "document_hash": document.content_hash,
                "document_version": document.version_id,
                "start": hit.start,
                "end": hit.end,
                "quote": query,
            },
        )
        if verification.status is not hit.status:
            _add_difference(differences, f"hits[{index}].status")
            hits_verified = False
        if verification.reason_code != hit.reason_code:
            _add_difference(differences, f"hits[{index}].reason_code")
            hits_verified = False

    matched = snapshot_matched and hits_verified and not differences
    return CorpusReportReplay(
        matched=matched,
        snapshot_matched=snapshot_matched,
        hits_verified=hits_verified,
        differences=tuple(differences),
    )
