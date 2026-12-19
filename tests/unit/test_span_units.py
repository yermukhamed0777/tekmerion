"""Tests for explicit code-point, UTF-8 byte, and UTF-16 offset conversion."""

from __future__ import annotations

import pytest

from tekmerion import (
    OFFSET_CONVENTION,
    RetrievalValidationError,
    SpanBounds,
    VerificationStatus,
    convert_offset_span,
    verify_offset_span,
)
from tekmerion.documents.models import Document

UNITS = ("codepoint", "utf8-byte", "utf16-unit")
MULTILINGUAL = (
    "A😀e\u0301\r\nҚазақ",
    "\ufeffabc\r\n😀",
    "e\u0301e\u0301αβ",
    "𝄞🎼x",
    "🇰🇿a",
    "é e\u0301",
    " \t\r\n",
    "\ufeff",
    "ab",
)


def document(text: str, *, document_id: str = "span-example") -> Document:
    return Document(
        document_id=document_id,
        version_id="1",
        text=text,
        title="Synthetic span example",
    )


def oracle_offset(text: str, codepoint: int, unit: str) -> int:
    prefix = text[:codepoint]
    if unit == "codepoint":
        return codepoint
    if unit == "utf8-byte":
        return len(prefix.encode("utf-8"))
    return len(prefix.encode("utf-16-le")) // 2


def all_oracle_bounds(text: str, start: int, end: int) -> dict[str, tuple[int, int]]:
    return {
        unit: (
            oracle_offset(text, start, unit),
            oracle_offset(text, end, unit),
        )
        for unit in UNITS
    }


@pytest.mark.parametrize("text", MULTILINGUAL)
def test_every_valid_boundary_pair_matches_prefix_encoding_oracle(text: str) -> None:
    doc = document(text)
    for start in range(len(text)):
        for end in range(start + 1, len(text) + 1):
            expected = all_oracle_bounds(text, start, end)
            for unit in UNITS:
                converted = convert_offset_span(
                    doc,
                    unit=unit,
                    start=expected[unit][0],
                    end=expected[unit][1],
                )
                assert converted.codepoint == SpanBounds(
                    "codepoint",
                    start,
                    end,
                )
                for other in UNITS:
                    assert getattr(converted, other.replace("-", "_")).start == expected[other][0]
                    assert getattr(converted, other.replace("-", "_")).end == expected[other][1]


def test_fixture_spans_all_verify_the_same_quote() -> None:
    text = "A😀e\u0301\r\nҚазақ"
    query = "Қазақ"
    doc = document(text)
    expected_bounds = {
        "codepoint": {"start": 6, "end": 11},
        "utf8-byte": {"start": 10, "end": 20},
        "utf16-unit": {"start": 7, "end": 12},
    }
    for unit, expected in expected_bounds.items():
        result = verify_offset_span(
            doc,
            query,
            unit=unit,
            start=expected["start"],
            end=expected["end"],
        )
        assert result.status is VerificationStatus.EXACT_MATCH
        assert result.reason_code == "exact_source_match"
        assert result.offset_convention == OFFSET_CONVENTION
        assert result.document_content_hash == doc.content_hash
        assert result.bounds.to_dict() == expected_bounds
        assert set(result.to_dict()) == {
            "status",
            "reason_code",
            "offset_convention",
            "document_content_hash",
            "bounds",
        }


def test_bom_crlf_combining_and_supplementary_units_are_literal() -> None:
    text = "\ufeffa\r\ne\u0301😀"
    doc = document(text)
    expected = {
        "bom": (0, 1, 0, 3, 0, 1),
        "crlf": (2, 4, 4, 6, 2, 4),
        "combining": (4, 6, 6, 9, 4, 6),
        "emoji": (6, 7, 9, 13, 6, 8),
    }
    for (
        _,
        (
            cp_start,
            cp_end,
            byte_start,
            byte_end,
            unit_start,
            unit_end,
        ),
    ) in expected.items():
        converted = convert_offset_span(
            doc,
            unit="codepoint",
            start=cp_start,
            end=cp_end,
        )
        assert converted.codepoint == SpanBounds("codepoint", cp_start, cp_end)
        assert converted.utf8_byte == SpanBounds("utf8-byte", byte_start, byte_end)
        assert converted.utf16_unit == SpanBounds("utf16-unit", unit_start, unit_end)


def test_bom_combining_and_whitespace_queries_verify_without_normalization() -> None:
    text = "\ufeffa b\r\n e\u0301"
    doc = document(text)
    cases = (
        ("\ufeff", "codepoint", 0, 1),
        ("\r\n", "codepoint", 4, 6),
        (" ", "utf8-byte", 4, 5),
        ("e\u0301", "utf16-unit", 7, 9),
    )
    for query, unit, start, end in cases:
        result = verify_offset_span(doc, query, unit=unit, start=start, end=end)
        assert result.status is VerificationStatus.EXACT_MATCH
        assert result.reason_code == "exact_source_match"


@pytest.mark.parametrize(
    ("unit", "start", "end"),
    [
        ("utf8-byte", 2, 20),
        ("utf8-byte", 10, 19),
        ("utf16-unit", 2, 12),
        ("utf16-unit", 0, 2),
        ("codepoint", 0, 12),
        ("codepoint", -1, 11),
        ("codepoint", 11, 6),
        ("codepoint", 6, 6),
        ("utf8-byte", 10, 20.0),
        ("utf8-byte", True, 20),
        ("utf8-byte", 10, None),
    ],
    ids=[
        "split-emoji-byte-start",
        "split-cyrillic-byte-end",
        "split-emoji-utf16-start",
        "split-cyrillic-utf16-end",
        "out-of-range-codepoint",
        "negative-start",
        "reversed",
        "empty",
        "float-offset",
        "bool-offset",
        "none-offset",
    ],
)
def test_invalid_spans_are_rejected(unit: str, start: object, end: object) -> None:
    with pytest.raises(RetrievalValidationError):
        convert_offset_span(
            document("A😀e\u0301\r\nҚазақ"),
            unit=unit,
            start=start,
            end=end,
        )


@pytest.mark.parametrize("unit", ["utf-8", "byte", "utf16", "", None, True])
def test_unknown_or_missing_unit_is_rejected(unit: object) -> None:
    with pytest.raises(RetrievalValidationError):
        convert_offset_span(
            document("abc"),
            unit=unit,
            start=0,
            end=1,
        )


def test_empty_document_rejects_empty_and_out_of_range_spans() -> None:
    doc = document("")
    for unit in UNITS:
        with pytest.raises(RetrievalValidationError):
            convert_offset_span(doc, unit=unit, start=0, end=0)
        with pytest.raises(RetrievalValidationError):
            convert_offset_span(doc, unit=unit, start=0, end=1)


def test_changed_query_is_a_structured_mismatch_not_relocated() -> None:
    doc = document("A😀e\u0301\r\nҚазақ")
    result = verify_offset_span(
        doc,
        "Қазақы",
        unit="utf8-byte",
        start=10,
        end=20,
    )
    assert result.status is VerificationStatus.QUOTE_MISMATCH
    assert result.reason_code == "quoted_text_differs_from_source"
    assert result.bounds.codepoint.to_dict() == {"start": 6, "end": 11}
    assert result.is_exact_match is False


def test_result_omits_text_query_identity_and_metadata_sentinels() -> None:
    text = "QUERY_SENTINEL_TEXT"
    query = "QUERY_SENTINEL_QUERY"
    doc = Document(
        document_id="DOCUMENT_ID_SENTINEL",
        version_id="VERSION_SENTINEL",
        text=text,
        title="TITLE_SENTINEL",
        source_id="SOURCE_SENTINEL",
        source_url="https://SOURCE_URL_SENTINEL.example",
    )
    result = verify_offset_span(
        doc,
        query,
        unit="codepoint",
        start=0,
        end=5,
    )
    serialized = str(result.to_dict())
    for sentinel in (
        "QUERY_SENTINEL_TEXT",
        "QUERY_SENTINEL_QUERY",
        "DOCUMENT_ID_SENTINEL",
        "VERSION_SENTINEL",
        "TITLE_SENTINEL",
        "SOURCE_SENTINEL",
        "SOURCE_URL_SENTINEL",
    ):
        assert sentinel not in serialized
