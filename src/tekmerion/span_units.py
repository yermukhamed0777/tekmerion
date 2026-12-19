"""Explicit code-point, UTF-8 byte, and UTF-16 span-unit conversion."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, cast

from tekmerion.citations.models import Citation
from tekmerion.citations.spans import OFFSET_CONVENTION
from tekmerion.citations.verification import VerificationStatus, verify_citation
from tekmerion.documents.models import Document
from tekmerion.exceptions import RetrievalValidationError

SPAN_UNITS = ("codepoint", "utf8-byte", "utf16-unit")
SpanUnit = Literal["codepoint", "utf8-byte", "utf16-unit"]

__all__ = [
    "SPAN_UNITS",
    "ConvertedOffsetSpan",
    "OffsetSpanVerification",
    "SpanBounds",
    "SpanUnit",
    "convert_offset_span",
    "verify_offset_span",
]


@dataclass(frozen=True)
class SpanBounds:
    """Zero-based end-exclusive span in one explicit offset unit."""

    unit: SpanUnit
    start: int
    end: int

    def to_dict(self) -> dict[str, int]:
        return {"start": self.start, "end": self.end}


@dataclass(frozen=True)
class ConvertedOffsetSpan:
    """The same converted span represented in all three supported units."""

    codepoint: SpanBounds
    utf8_byte: SpanBounds
    utf16_unit: SpanBounds

    @property
    def codepoint_start(self) -> int:
        return self.codepoint.start

    @property
    def codepoint_end(self) -> int:
        return self.codepoint.end

    @property
    def utf8_byte_start(self) -> int:
        return self.utf8_byte.start

    @property
    def utf8_byte_end(self) -> int:
        return self.utf8_byte.end

    @property
    def utf16_unit_start(self) -> int:
        return self.utf16_unit.start

    @property
    def utf16_unit_end(self) -> int:
        return self.utf16_unit.end

    def to_dict(self) -> dict[str, dict[str, int]]:
        return {
            "codepoint": self.codepoint.to_dict(),
            "utf8-byte": self.utf8_byte.to_dict(),
            "utf16-unit": self.utf16_unit.to_dict(),
        }


@dataclass(frozen=True)
class OffsetSpanVerification:
    """Safe verifier status plus canonical content hash and three-unit bounds."""

    status: VerificationStatus
    reason_code: str
    offset_convention: str
    document_content_hash: str
    bounds: ConvertedOffsetSpan

    @property
    def is_exact_match(self) -> bool:
        return self.status is VerificationStatus.EXACT_MATCH

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status.value,
            "reason_code": self.reason_code,
            "offset_convention": self.offset_convention,
            "document_content_hash": self.document_content_hash,
            "bounds": self.bounds.to_dict(),
        }


def _validated_unit(unit: object) -> SpanUnit:
    if not isinstance(unit, str) or unit not in SPAN_UNITS:
        raise RetrievalValidationError(
            "unit must be exactly 'codepoint', 'utf8-byte', or 'utf16-unit'."
        )
    return cast(SpanUnit, unit)


def _validated_boundaries(text_length: int, start: object, end: object) -> tuple[int, int]:
    if (
        isinstance(start, bool)
        or isinstance(end, bool)
        or not isinstance(start, int)
        or not isinstance(end, int)
    ):
        raise RetrievalValidationError("start and end offsets must both be integers.")
    if start < 0 or end < 0:
        raise RetrievalValidationError("start and end offsets must be non-negative.")
    if end < start:
        raise RetrievalValidationError("end offset must not be smaller than start offset.")
    if start == end:
        raise RetrievalValidationError("start and end offsets must describe a non-empty span.")
    if start > text_length or end > text_length:
        raise RetrievalValidationError(
            "the span extends beyond the document in the requested unit."
        )
    return start, end


def convert_offset_span(
    document: Document,
    *,
    unit: object,
    start: object,
    end: object,
) -> ConvertedOffsetSpan:
    """Convert one explicit-unit span against the original document text."""
    if not isinstance(document, Document):
        raise RetrievalValidationError("document must be a Document instance.")
    validated_unit = _validated_unit(unit)
    if validated_unit == "codepoint":
        start, end = _validated_boundaries(len(document.text), start, end)
    else:
        if (
            isinstance(start, bool)
            or isinstance(end, bool)
            or not isinstance(start, int)
            or not isinstance(end, int)
        ):
            raise RetrievalValidationError("start and end offsets must both be integers.")
        if start < 0 or end < 0:
            raise RetrievalValidationError("start and end offsets must be non-negative.")
        if end < start:
            raise RetrievalValidationError("end offset must not be smaller than start offset.")
        if start == end:
            raise RetrievalValidationError("start and end offsets must describe a non-empty span.")

    codepoint_offset = 0
    utf8_offset = 0
    utf16_offset = 0
    start_record: tuple[int, int, int] | None = (0, 0, 0) if start == 0 else None
    end_record: tuple[int, int, int] | None = None

    def position() -> int:
        if validated_unit == "codepoint":
            return codepoint_offset
        if validated_unit == "utf8-byte":
            return utf8_offset
        return utf16_offset

    for character in document.text:
        codepoint_offset += 1
        utf8_offset += len(character.encode("utf-8"))
        utf16_offset += 2 if ord(character) > 0xFFFF else 1
        current = position()
        if start_record is None and current == start:
            start_record = (codepoint_offset, utf8_offset, utf16_offset)
        if end_record is None and current == end:
            end_record = (codepoint_offset, utf8_offset, utf16_offset)
        if start_record is not None and end_record is not None:
            break

    if start_record is None or end_record is None:
        total = position()
        if start > total or end > total:
            raise RetrievalValidationError(
                "the span extends beyond the document in the requested unit."
            )
        raise RetrievalValidationError(
            "the span boundary falls inside a character in the requested unit."
        )

    start_codepoint, start_utf8, start_utf16 = start_record
    end_codepoint, end_utf8, end_utf16 = end_record
    return ConvertedOffsetSpan(
        codepoint=SpanBounds(
            unit="codepoint",
            start=start_codepoint,
            end=end_codepoint,
        ),
        utf8_byte=SpanBounds(
            unit="utf8-byte",
            start=start_utf8,
            end=end_utf8,
        ),
        utf16_unit=SpanBounds(
            unit="utf16-unit",
            start=start_utf16,
            end=end_utf16,
        ),
    )


def verify_offset_span(
    document: Document,
    query: object,
    *,
    unit: object,
    start: object,
    end: object,
) -> OffsetSpanVerification:
    """Verify a supplied literal query at an explicitly converted span."""
    converted = convert_offset_span(document, unit=unit, start=start, end=end)
    codepoint = converted.codepoint
    citation = Citation(
        document_id=document.document_id,
        document_hash=document.content_hash,
        document_version=document.version_id,
        start=codepoint.start,
        end=codepoint.end,
        quote=cast(str, query),
    )
    verification = verify_citation(document, citation)
    return OffsetSpanVerification(
        status=verification.status,
        reason_code=verification.reason_code,
        offset_convention=OFFSET_CONVENTION,
        document_content_hash=document.content_hash,
        bounds=converted,
    )
