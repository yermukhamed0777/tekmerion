"""Strict external citation envelopes bound to an explicit source identity."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from tekmerion.citations.models import Citation
from tekmerion.citations.verification import VerificationStatus, verify_citation
from tekmerion.documents.hashing import is_sha256_hex
from tekmerion.documents.models import Document
from tekmerion.exceptions import (
    RetrievalValidationError,
    SerializationError,
    TekmerionError,
)
from tekmerion.io.json_io import DEFAULT_MAX_JSON_BYTES, _read_json_file
from tekmerion.span_units import (
    SPAN_UNITS,
    ConvertedOffsetSpan,
    SpanUnit,
    convert_offset_span,
)

EXTERNAL_CITATION_KIND = "tekmerion.external_citation"
EXTERNAL_CITATION_SCHEMA_VERSION = "1.0"
_ENVELOPE_FIELDS = frozenset({"schema_version", "kind", "citation"})
_CITATION_FIELDS = frozenset(
    {
        "document_id",
        "document_version",
        "document_hash",
        "quote",
        "unit",
        "start",
        "end",
    }
)
_EXTERNAL_FILE_ERROR = (
    "external citation file must be a readable Tekmerion external citation JSON file."
)

__all__ = [
    "EXTERNAL_CITATION_KIND",
    "EXTERNAL_CITATION_SCHEMA_VERSION",
    "ExternalCitation",
    "ExternalCitationVerification",
    "external_citation_from_payload",
    "load_external_citation_file",
    "verify_external_citation",
]


@dataclass(frozen=True)
class ExternalCitation:
    """Validated caller-supplied identity, literal quote, unit and span."""

    document_id: str
    document_version: str
    document_hash: str
    quote: str
    unit: SpanUnit
    start: int
    end: int


@dataclass(frozen=True)
class ExternalCitationVerification:
    """Safe external verification result without text, quote, or labels."""

    status: VerificationStatus
    reason_code: str
    unit: SpanUnit
    document_content_hash: str
    bounds: ConvertedOffsetSpan | None

    @property
    def is_exact_match(self) -> bool:
        return self.status is VerificationStatus.EXACT_MATCH

    def to_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "status": self.status.value,
            "reason_code": self.reason_code,
            "unit": self.unit,
            "document_content_hash": self.document_content_hash,
        }
        if self.bounds is not None:
            payload["bounds"] = self.bounds.to_dict()
        return payload


def _non_empty_string(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SerializationError(f"{name} must be a non-empty string.")
    return value


def external_citation_from_payload(payload: object) -> ExternalCitation:
    """Strictly parse the versioned external-citation envelope."""
    if not isinstance(payload, Mapping):
        raise SerializationError(
            "external citation envelope must be a JSON object with exactly "
            "schema_version, kind, and citation."
        )
    if set(payload) != _ENVELOPE_FIELDS:
        raise SerializationError(
            "external citation envelope must contain exactly schema_version, kind, and citation."
        )
    if (
        payload["schema_version"] != EXTERNAL_CITATION_SCHEMA_VERSION
        or payload["kind"] != EXTERNAL_CITATION_KIND
    ):
        raise SerializationError(
            "external citation envelope must use schema_version '1.0' and "
            "kind 'tekmerion.external_citation'."
        )
    citation = payload["citation"]
    if not isinstance(citation, Mapping):
        raise SerializationError(
            "external citation must be a JSON object with exactly document_id, "
            "document_version, document_hash, quote, unit, start, and end."
        )
    if set(citation) != _CITATION_FIELDS:
        raise SerializationError(
            "external citation must contain exactly document_id, "
            "document_version, document_hash, quote, unit, start, and end."
        )
    document_id = _non_empty_string(citation["document_id"], "document_id")
    document_version = _non_empty_string(
        citation["document_version"],
        "document_version",
    )
    document_hash = citation["document_hash"]
    if not isinstance(document_hash, str) or not is_sha256_hex(document_hash):
        raise SerializationError("document_hash must be a 64-character hexadecimal SHA-256 value.")
    quote = citation["quote"]
    if not isinstance(quote, str) or quote == "":
        raise SerializationError("quote must be a non-empty string.")
    unit = citation["unit"]
    if not isinstance(unit, str) or unit not in SPAN_UNITS:
        raise SerializationError("unit must be exactly 'codepoint', 'utf8-byte', or 'utf16-unit'.")
    start = citation["start"]
    end = citation["end"]
    if (
        isinstance(start, bool)
        or isinstance(end, bool)
        or not isinstance(start, int)
        or not isinstance(end, int)
    ):
        raise SerializationError("start and end offsets must both be integers.")
    return ExternalCitation(
        document_id=document_id,
        document_version=document_version,
        document_hash=document_hash,
        quote=quote,
        unit=cast(SpanUnit, unit),
        start=start,
        end=end,
    )


def load_external_citation_file(
    path: str | Path,
    *,
    max_bytes: int = DEFAULT_MAX_JSON_BYTES,
) -> ExternalCitation:
    """Load a bounded strict external-citation JSON file."""
    try:
        payload = _read_json_file(path, max_bytes=max_bytes)
    except (TekmerionError, OSError, UnicodeError, ValueError, OverflowError) as exc:
        raise SerializationError(_EXTERNAL_FILE_ERROR) from exc
    return external_citation_from_payload(payload)


def _identity_failure(
    document: Document,
    external: ExternalCitation,
) -> tuple[VerificationStatus, str] | None:
    if external.document_id != document.document_id:
        return (
            VerificationStatus.DOCUMENT_NOT_FOUND,
            "document_id_mismatch",
        )
    if external.document_hash.lower() != document.content_hash.lower():
        return (
            VerificationStatus.VERSION_MISMATCH,
            "document_hash_mismatch",
        )
    if external.document_version != document.version_id:
        return (
            VerificationStatus.VERSION_MISMATCH,
            "document_version_mismatch",
        )
    return None


def verify_external_citation(
    document: Document,
    external: ExternalCitation,
) -> ExternalCitationVerification:
    """Verify a caller-bound external citation after identity-first preflight."""
    if not isinstance(document, Document):
        raise RetrievalValidationError("document must be a Document instance.")
    if not isinstance(external, ExternalCitation):
        raise RetrievalValidationError("external must be an ExternalCitation instance.")
    failure = _identity_failure(document, external)
    if failure is not None:
        status, reason_code = failure
        return ExternalCitationVerification(
            status=status,
            reason_code=reason_code,
            unit=external.unit,
            document_content_hash=document.content_hash,
            bounds=None,
        )

    converted = convert_offset_span(
        document,
        unit=external.unit,
        start=external.start,
        end=external.end,
    )
    citation = Citation(
        document_id=external.document_id,
        document_hash=external.document_hash,
        document_version=external.document_version,
        start=converted.codepoint.start,
        end=converted.codepoint.end,
        quote=external.quote,
    )
    verification = verify_citation(document, citation)
    return ExternalCitationVerification(
        status=verification.status,
        reason_code=verification.reason_code,
        unit=external.unit,
        document_content_hash=document.content_hash,
        bounds=converted,
    )
