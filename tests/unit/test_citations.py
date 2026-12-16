"""Tests for citation spans, Unicode offsets, and deterministic verification."""

from __future__ import annotations

import math

import pytest

from tekmerion import (
    OFFSET_CONVENTION,
    Citation,
    CitationVerifier,
    Document,
    VerificationStatus,
    verify_citation,
)
from tekmerion.citations.spans import source_text_at, span_issue
from tekmerion.documents.hashing import hash_text


def make_document(
    text: str = "Water freezes at 0°C under standard conditions.",
    document_id: str = "doc-1",
) -> Document:
    return Document(document_id=document_id, text=text, version_id="7")


def make_citation(
    document: Document,
    *,
    start: int = 0,
    end: int = 19,
    quote: str = "Water freezes at 0°",
    citation_id: str | None = "c-1",
    document_version: str | None = None,
) -> Citation:
    return Citation(
        citation_id=citation_id,
        document_id=document.document_id,
        document_hash=document.content_hash,
        document_version=document_version,
        start=start,
        end=end,
        quote=quote,
    )


def test_offset_convention_is_explicit() -> None:
    assert "zero-based" in OFFSET_CONVENTION
    assert "Unicode code-point" in OFFSET_CONVENTION
    assert "exclusive end" in OFFSET_CONVENTION


def test_span_issue_accepts_valid_and_rejects_invalid_spans() -> None:
    assert span_issue(0, 5, 10) is None
    assert span_issue(9, 10, 10) is None
    assert span_issue(-1, 5, 10) == "negative_start"
    assert span_issue(0, -1, 10) == "negative_end"
    assert span_issue(5, 4, 10) == "reversed_span"
    assert span_issue(0, 11, 10) == "out_of_range"
    assert span_issue(11, 11, 10) == "out_of_range"
    assert span_issue(5, 5, 10) == "zero_length_span"
    assert span_issue(True, 5, 10) == "offsets_not_integers"
    assert span_issue("0", 5, 10) == "offsets_not_integers"
    assert span_issue(0, math.nan, 10) == "offsets_not_integers"


def test_source_text_at_returns_exact_slice_and_rejects_invalid_span() -> None:
    assert source_text_at("Привет, мир!", 8, 11) == "мир"
    with pytest.raises(ValueError, match="at least one character"):
        source_text_at("Text", 2, 2)
    with pytest.raises(ValueError, match="must be a string"):
        source_text_at(5, 0, 1)  # type: ignore[arg-type]


def test_citation_to_dict_omits_unset_optional_fields() -> None:
    citation = Citation(
        document_id="d",
        document_hash="a" * 64,
        start=0,
        end=1,
        quote="x",
    )
    assert citation.to_dict() == {
        "document_id": "d",
        "document_hash": "a" * 64,
        "start": 0,
        "end": 1,
        "quote": "x",
    }


def test_citation_to_dict_includes_optional_fields() -> None:
    citation = Citation(
        citation_id="c",
        document_id="d",
        document_hash="a" * 64,
        document_version="v1",
        start=0,
        end=1,
        quote="x",
    )
    payload = citation.to_dict()
    assert payload["citation_id"] == "c"
    assert payload["document_version"] == "v1"


def test_exact_match() -> None:
    document = make_document()
    result = CitationVerifier().verify(document, make_citation(document))
    assert result.status is VerificationStatus.EXACT_MATCH
    assert result.reason_code == "exact_source_match"
    assert result.is_exact_match is True
    assert result.quote_matches_source is True
    assert result.quote_length == 19
    assert result.actual_content_hash == document.content_hash
    assert result.actual_document_version == "7"
    assert "does not establish" in result.message
    payload = result.to_dict()
    assert payload["status"] == "EXACT_MATCH"
    assert "quote" not in payload
    assert "text" not in payload


def test_verify_citation_wrapper_uses_same_result() -> None:
    document = make_document()
    result = verify_citation(document, make_citation(document))
    assert result.status is VerificationStatus.EXACT_MATCH


def test_missing_document() -> None:
    document = make_document()
    result = CitationVerifier().verify(None, make_citation(document))
    assert result.status is VerificationStatus.DOCUMENT_NOT_FOUND
    assert result.reason_code == "document_not_available"
    assert result.actual_content_hash is None
    assert result.expected_content_hash == document.content_hash


def test_document_id_mismatch() -> None:
    source = make_document()
    supplied = make_document("Other text.", document_id="other-doc")
    result = CitationVerifier().verify(supplied, make_citation(source))
    assert result.status is VerificationStatus.DOCUMENT_NOT_FOUND
    assert result.reason_code == "document_id_mismatch"
    assert result.actual_content_hash is None


def test_document_hash_version_mismatch() -> None:
    document = make_document()
    citation = make_citation(document)
    old_citation = Citation(
        document_id=citation.document_id,
        document_hash=hash_text("Water freezes at 0°C."),
        start=citation.start,
        end=citation.end,
        quote=citation.quote,
    )
    result = CitationVerifier().verify(document, old_citation)
    assert result.status is VerificationStatus.VERSION_MISMATCH
    assert result.reason_code == "document_hash_mismatch"
    assert result.expected_content_hash == old_citation.document_hash
    assert result.actual_content_hash == document.content_hash


def test_document_version_label_mismatch() -> None:
    document = make_document()
    citation = make_citation(document, document_version="6")
    result = CitationVerifier().verify(document, citation)
    assert result.status is VerificationStatus.VERSION_MISMATCH
    assert result.reason_code == "document_version_mismatch"
    assert result.expected_document_version == "6"
    assert result.actual_document_version == "7"


def test_matching_version_label_is_accepted() -> None:
    document = make_document()
    assert (
        CitationVerifier().verify(document, make_citation(document, document_version="7")).status
        is VerificationStatus.EXACT_MATCH
    )


def test_uppercase_document_hash_is_accepted() -> None:
    document = make_document()
    citation = Citation(
        document_id=document.document_id,
        document_hash=document.content_hash.upper(),
        start=0,
        end=19,
        quote="Water freezes at 0°",
    )
    result = CitationVerifier().verify(document, citation)
    assert result.status is VerificationStatus.EXACT_MATCH
    assert result.expected_content_hash == document.content_hash


@pytest.mark.parametrize(
    ("start", "end", "reason"),
    [
        (-1, 5, "negative_start"),
        (0, -1, "negative_end"),
        (10, 5, "reversed_span"),
        (0, 1000, "out_of_range"),
        (5, 5, "zero_length_span"),
    ],
)
def test_invalid_spans_for_citation_objects(start: int, end: int, reason: str) -> None:
    document = make_document()
    citation = Citation(
        document_id=document.document_id,
        document_hash=document.content_hash,
        start=start,
        end=end,
        quote="x",
    )
    result = CitationVerifier().verify(document, citation)
    assert result.status is VerificationStatus.INVALID_SPAN
    assert result.reason_code == reason
    assert result.start == start
    assert result.end == end
    assert result.quote_matches_source is None


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("start", True, "offsets_not_integers"),
        ("end", "5", "offsets_not_integers"),
        ("start", 1.5, "offsets_not_integers"),
        ("document_id", 5, "invalid_document_id"),
        ("document_id", " ", "invalid_document_id"),
        ("citation_id", "", "invalid_citation_id"),
        ("document_version", 1, "invalid_document_version"),
        ("document_hash", "abc", "invalid_document_hash_format"),
        ("document_hash", None, "invalid_document_hash_format"),
        ("quote", 5, "quote_not_string"),
        ("quote", "", "empty_quote"),
    ],
)
def test_structural_field_errors_are_malformed_citations(
    field: str, value: object, reason: str
) -> None:
    document = make_document()
    payload = make_citation(document).to_dict()
    payload[field] = value
    result = CitationVerifier().verify(document, payload)
    assert result.status is VerificationStatus.MALFORMED_CITATION
    assert result.reason_code == reason


@pytest.mark.parametrize(
    "payload",
    [
        None,
        "not-an-object",
        [],
        5,
    ],
)
def test_non_object_citation_is_malformed(payload: object) -> None:
    document = make_document()
    result = CitationVerifier().verify(document, payload)
    assert result.status is VerificationStatus.MALFORMED_CITATION
    assert result.reason_code == "citation_not_object"


@pytest.mark.parametrize(
    "field",
    ["document_id", "document_hash", "start", "end", "quote"],
)
def test_missing_required_fields_are_malformed(field: str) -> None:
    document = make_document()
    payload = make_citation(document).to_dict()
    del payload[field]
    result = CitationVerifier().verify(document, payload)
    assert result.status is VerificationStatus.MALFORMED_CITATION
    assert result.reason_code == "missing_field"
    assert field in result.message


def test_unknown_citation_field_is_malformed() -> None:
    document = make_document()
    payload = make_citation(document).to_dict()
    payload["unexpected"] = True
    result = CitationVerifier().verify(document, payload)
    assert result.status is VerificationStatus.MALFORMED_CITATION
    assert result.reason_code == "unknown_field"


def test_malformed_citation_is_detected_before_document_checks() -> None:
    result = CitationVerifier().verify(None, {"document_id": "doc-1"})
    assert result.status is VerificationStatus.MALFORMED_CITATION
    assert result.reason_code == "missing_field"


def test_version_mismatch_is_checked_before_span() -> None:
    document = make_document()
    citation = Citation(
        document_id=document.document_id,
        document_hash=hash_text("old"),
        start=-1,
        end=5,
        quote="x",
    )
    result = CitationVerifier().verify(document, citation)
    assert result.status is VerificationStatus.VERSION_MISMATCH


def test_quote_mismatch_with_valid_span() -> None:
    document = make_document()
    citation = Citation(
        document_id=document.document_id,
        document_hash=document.content_hash,
        start=0,
        end=19,
        quote="water freezes at 0°",
    )
    result = CitationVerifier().verify(document, citation)
    assert result.status is VerificationStatus.QUOTE_MISMATCH
    assert result.reason_code == "quoted_text_differs_from_source"
    assert result.quote_matches_source is False
    assert result.actual_content_hash == document.content_hash


def test_unicode_codepoint_offsets_russian_and_kazakh() -> None:
    russian = make_document("Вода замерзает при 0 °C при стандартных условиях.", "ru-doc")
    quote = "Вода замерзает при 0 °C"
    start = russian.text.index(quote)
    citation = Citation(
        document_id=russian.document_id,
        document_hash=russian.content_hash,
        start=start,
        end=start + len(quote),
        quote=quote,
    )
    assert CitationVerifier().verify(russian, citation).status is VerificationStatus.EXACT_MATCH

    kazakh = make_document("Су 0 °C-та қалыпты жағдайда тоңады.", "kk-doc")
    kazakh_quote = "0 °C-та қалыпты жағдайда"
    start = kazakh.text.index(kazakh_quote)
    citation = Citation(
        document_id=kazakh.document_id,
        document_hash=kazakh.content_hash,
        start=start,
        end=start + len(kazakh_quote),
        quote=kazakh_quote,
    )
    assert CitationVerifier().verify(kazakh, citation).status is VerificationStatus.EXACT_MATCH


def test_emoji_counts_as_one_unicode_code_point() -> None:
    document = make_document("A😀B", "emoji-doc")
    citation = Citation(
        document_id=document.document_id,
        document_hash=document.content_hash,
        start=1,
        end=2,
        quote="😀",
    )
    result = CitationVerifier().verify(document, citation)
    assert result.status is VerificationStatus.EXACT_MATCH
    assert result.start == 1
    assert result.end == 2


def test_source_offsets_are_code_points_not_utf8_bytes() -> None:
    document = make_document("Привет, мир!", "ru-doc")
    quote = "мир"
    codepoint_start = document.text.index(quote)
    citation = Citation(
        document_id=document.document_id,
        document_hash=document.content_hash,
        start=codepoint_start,
        end=codepoint_start + len(quote),
        quote=quote,
    )
    result = CitationVerifier().verify(document, citation)
    assert result.status is VerificationStatus.EXACT_MATCH
    assert result.start == 8
    assert result.end == 11


def test_combining_marks_are_individually_counted() -> None:
    text = "Re\u0301sume\u0301"
    document = make_document(f"{text}: synthetic.", "combining-doc")
    citation = Citation(
        document_id=document.document_id,
        document_hash=document.content_hash,
        start=0,
        end=len(text),
        quote=text,
    )
    assert CitationVerifier().verify(document, citation).status is VerificationStatus.EXACT_MATCH
    assert len(text) == 8


def test_nfc_and_nfd_are_not_silently_treated_as_identical() -> None:
    nfd_quote = "Re\u0301sume\u0301"
    nfc_quote = "Résumé"
    document = make_document("Résumé: NFC form.", "nfc-doc")
    citation = Citation(
        document_id=document.document_id,
        document_hash=document.content_hash,
        start=0,
        end=len(nfc_quote),
        quote=nfd_quote,
    )
    result = CitationVerifier().verify(document, citation)
    assert result.status is VerificationStatus.QUOTE_MISMATCH
    assert result.quote_length == 8


def test_repeated_quotation_uses_the_supplied_span() -> None:
    document = make_document("Repeat: alpha. Again: alpha.", "repeat-doc")
    start = document.text.rindex("alpha")
    citation = Citation(
        document_id=document.document_id,
        document_hash=document.content_hash,
        start=start,
        end=start + 5,
        quote="alpha",
    )
    assert CitationVerifier().verify(document, citation).status is VerificationStatus.EXACT_MATCH
    assert start == 22


def test_mixed_language_punctuation_span() -> None:
    document = make_document(
        "The term «интерференция» (interference) appears in this mixed-language note.",
        "mixed-doc",
    )
    quote = "«интерференция» (interference)"
    start = document.text.index(quote)
    citation = Citation(
        document_id=document.document_id,
        document_hash=document.content_hash,
        start=start,
        end=start + len(quote),
        quote=quote,
    )
    assert CitationVerifier().verify(document, citation).status is VerificationStatus.EXACT_MATCH


def test_verifier_rejects_wrong_document_type() -> None:
    document = make_document()
    with pytest.raises(TypeError, match="Document"):
        CitationVerifier().verify(
            "not-a-document",  # type: ignore[arg-type]
            make_citation(document),
        )


def test_verification_never_assigns_a_relationship() -> None:
    document = make_document()
    result = CitationVerifier().verify(document, make_citation(document))
    assert not hasattr(result, "relationship")
    assert "relationship" not in result.to_dict()
