"""Deterministic citation verification with structured statuses."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum

from tekmerion.citations.models import Citation
from tekmerion.citations.spans import SPAN_ISSUE_MESSAGES, span_issue
from tekmerion.documents.hashing import is_sha256_hex
from tekmerion.documents.models import Document


class VerificationStatus(str, Enum):
    """Deterministic outcome of comparing a citation with a source version."""

    EXACT_MATCH = "EXACT_MATCH"
    DOCUMENT_NOT_FOUND = "DOCUMENT_NOT_FOUND"
    VERSION_MISMATCH = "VERSION_MISMATCH"
    INVALID_SPAN = "INVALID_SPAN"
    QUOTE_MISMATCH = "QUOTE_MISMATCH"
    MALFORMED_CITATION = "MALFORMED_CITATION"


@dataclass(frozen=True)
class CitationVerificationResult:
    """Structured result without document text or quoted passages."""

    status: VerificationStatus
    reason_code: str
    message: str
    document_id: str | None = None
    citation_id: str | None = None
    start: int | None = None
    end: int | None = None
    expected_content_hash: str | None = None
    actual_content_hash: str | None = None
    expected_document_version: str | None = None
    actual_document_version: str | None = None
    quote_length: int | None = None
    quote_matches_source: bool | None = None

    @property
    def is_exact_match(self) -> bool:
        """Whether the quoted span matches the identified source version."""
        return self.status is VerificationStatus.EXACT_MATCH

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status.value,
            "reason_code": self.reason_code,
            "message": self.message,
            "document_id": self.document_id,
            "citation_id": self.citation_id,
            "start": self.start,
            "end": self.end,
            "expected_content_hash": self.expected_content_hash,
            "actual_content_hash": self.actual_content_hash,
            "expected_document_version": self.expected_document_version,
            "actual_document_version": self.actual_document_version,
            "quote_length": self.quote_length,
            "quote_matches_source": self.quote_matches_source,
        }


_CITATION_FIELDS = frozenset(
    {
        "citation_id",
        "document_id",
        "document_hash",
        "document_version",
        "start",
        "end",
        "quote",
    }
)
_REQUIRED_CITATION_FIELDS = (
    "document_id",
    "document_hash",
    "start",
    "end",
    "quote",
)


class _MalformedCitation(Exception):
    def __init__(
        self,
        reason_code: str,
        message: str,
        *,
        citation_id: str | None = None,
        document_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.reason_code = reason_code
        self.message = message
        self.citation_id = citation_id
        self.document_id = document_id


@dataclass(frozen=True)
class _CitationFields:
    document_id: str
    document_hash: str
    start: int
    end: int
    quote: str
    citation_id: str | None
    document_version: str | None


def _safe_non_empty(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value
    return None


def _read_citation(citation: object) -> _CitationFields:
    if isinstance(citation, Citation):
        raw: Mapping[str, object] = {
            "citation_id": citation.citation_id,
            "document_id": citation.document_id,
            "document_hash": citation.document_hash,
            "document_version": citation.document_version,
            "start": citation.start,
            "end": citation.end,
            "quote": citation.quote,
        }
        is_mapping = False
    elif isinstance(citation, Mapping):
        raw = citation
        is_mapping = True
    else:
        raise _MalformedCitation(
            "citation_not_object",
            "Citation must be an object with document_id, document_hash, start, "
            "end, and quote fields.",
        )

    citation_hint = _safe_non_empty(raw.get("citation_id"))
    document_hint = _safe_non_empty(raw.get("document_id"))

    def malformed(reason_code: str, message: str) -> _MalformedCitation:
        return _MalformedCitation(
            reason_code,
            message,
            citation_id=citation_hint,
            document_id=document_hint,
        )

    if is_mapping:
        unknown = [key for key in raw if key not in _CITATION_FIELDS]
        if unknown:
            names = ", ".join(sorted(str(key) for key in unknown))
            raise malformed("unknown_field", f"Citation has unknown field(s): {names}.")
        for name in _REQUIRED_CITATION_FIELDS:
            if name not in raw:
                raise malformed("missing_field", f"Citation is missing required field {name!r}.")

    document_id = raw.get("document_id")
    if _safe_non_empty(document_id) is None:
        raise malformed("invalid_document_id", "document_id must be a non-empty string.")

    citation_id_value = raw.get("citation_id")
    if citation_id_value is not None and _safe_non_empty(citation_id_value) is None:
        raise malformed("invalid_citation_id", "citation_id must be a non-empty string or null.")

    version_value = raw.get("document_version")
    if version_value is not None and _safe_non_empty(version_value) is None:
        raise malformed(
            "invalid_document_version",
            "document_version must be a non-empty string or null.",
        )

    document_hash = raw.get("document_hash")
    if not isinstance(document_hash, str) or not is_sha256_hex(document_hash):
        raise malformed(
            "invalid_document_hash_format",
            "document_hash must be a 64-character hexadecimal SHA-256 value.",
        )

    start = raw.get("start")
    end = raw.get("end")
    if (
        isinstance(start, bool)
        or isinstance(end, bool)
        or not isinstance(start, int)
        or not isinstance(end, int)
    ):
        raise malformed("offsets_not_integers", "start and end offsets must both be integers.")

    quote = raw.get("quote")
    if not isinstance(quote, str):
        raise malformed("quote_not_string", "quote must be a string.")
    if not quote:
        raise malformed("empty_quote", "quote must not be empty.")

    # The checks above establish the types, so these casts are local to the
    # validated branch.
    return _CitationFields(
        document_id=document_id,  # type: ignore[arg-type]
        document_hash=document_hash.lower(),
        start=start,
        end=end,
        quote=quote,
        citation_id=citation_id_value,  # type: ignore[arg-type]
        document_version=version_value,  # type: ignore[arg-type]
    )


class CitationVerifier:
    """Check citation structure, source identity, offsets, and exact quotation."""

    def verify(
        self,
        document: Document | None,
        citation: Citation | Mapping[str, object] | object,
    ) -> CitationVerificationResult:
        """Verify one citation against at most one supplied document.

        ``document=None`` means the referenced document is unavailable. A
        supplied document with a different identifier is also reported as
        ``DOCUMENT_NOT_FOUND`` because no matching document was available.
        """
        if document is not None and not isinstance(document, Document):
            raise TypeError("document must be a Document instance or None.")
        try:
            fields = _read_citation(citation)
        except _MalformedCitation as exc:
            return CitationVerificationResult(
                status=VerificationStatus.MALFORMED_CITATION,
                reason_code=exc.reason_code,
                message=exc.message,
                document_id=exc.document_id,
                citation_id=exc.citation_id,
            )

        base_fields: dict[str, object] = {
            "document_id": fields.document_id,
            "citation_id": fields.citation_id,
            "start": fields.start,
            "end": fields.end,
            "expected_content_hash": fields.document_hash,
            "expected_document_version": fields.document_version,
            "quote_length": len(fields.quote),
        }

        if document is None:
            return CitationVerificationResult(
                status=VerificationStatus.DOCUMENT_NOT_FOUND,
                reason_code="document_not_available",
                message="No source document was supplied for this citation.",
                **base_fields,  # type: ignore[arg-type]
            )
        if fields.document_id != document.document_id:
            return CitationVerificationResult(
                status=VerificationStatus.DOCUMENT_NOT_FOUND,
                reason_code="document_id_mismatch",
                message="The supplied document has a different document_id from the citation.",
                **base_fields,  # type: ignore[arg-type]
            )
        if fields.document_hash != document.content_hash:
            return CitationVerificationResult(
                status=VerificationStatus.VERSION_MISMATCH,
                reason_code="document_hash_mismatch",
                message=(
                    "The citation expects a different source content hash from the "
                    "supplied document version."
                ),
                actual_content_hash=document.content_hash,
                actual_document_version=document.version_id,
                **base_fields,  # type: ignore[arg-type]
            )
        if fields.document_version is not None and fields.document_version != document.version_id:
            return CitationVerificationResult(
                status=VerificationStatus.VERSION_MISMATCH,
                reason_code="document_version_mismatch",
                message=(
                    "The citation expects a different document version label from "
                    "the supplied document."
                ),
                actual_content_hash=document.content_hash,
                actual_document_version=document.version_id,
                **base_fields,  # type: ignore[arg-type]
            )

        problem = span_issue(fields.start, fields.end, len(document.text))
        if problem is not None:
            return CitationVerificationResult(
                status=VerificationStatus.INVALID_SPAN,
                reason_code=problem,
                message=SPAN_ISSUE_MESSAGES[problem],
                actual_content_hash=document.content_hash,
                actual_document_version=document.version_id,
                **base_fields,  # type: ignore[arg-type]
            )

        matches = document.text[fields.start : fields.end] == fields.quote
        if not matches:
            return CitationVerificationResult(
                status=VerificationStatus.QUOTE_MISMATCH,
                reason_code="quoted_text_differs_from_source",
                message=(
                    "The citation quote does not equal the source slice at the supplied offsets."
                ),
                actual_content_hash=document.content_hash,
                actual_document_version=document.version_id,
                quote_matches_source=False,
                **base_fields,  # type: ignore[arg-type]
            )
        return CitationVerificationResult(
            status=VerificationStatus.EXACT_MATCH,
            reason_code="exact_source_match",
            message=(
                "The quote matches the identified source version at the supplied "
                "offsets. This does not establish that any associated claim is true."
            ),
            actual_content_hash=document.content_hash,
            actual_document_version=document.version_id,
            quote_matches_source=True,
            **base_fields,  # type: ignore[arg-type]
        )


def verify_citation(
    document: Document | None,
    citation: Citation | Mapping[str, object] | object,
) -> CitationVerificationResult:
    """Convenience wrapper around ``CitationVerifier().verify``."""
    return CitationVerifier().verify(document=document, citation=citation)
