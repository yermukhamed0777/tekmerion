"""Tests for bounded literal location and verification."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import tekmerion.locate as locate_module
from tekmerion import (
    CitationVerificationResult,
    Document,
    RetrievalValidationError,
    VerificationStatus,
    iter_literal_citations,
    locate_literal_citations,
)
from tekmerion.exceptions import SerializationError
from tekmerion.io.json_io import (
    load_citation_payload_file,
    load_document_file,
    load_query_string_file,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
WATER_DOCUMENT = PROJECT_ROOT / "examples" / "fixtures" / "water_document.json"
WATER_CITATION = PROJECT_ROOT / "examples" / "fixtures" / "water_citation.json"
WATER_QUERY = PROJECT_ROOT / "examples" / "fixtures" / "water_query.json"


def _oracle(text: str, query: str) -> list[tuple[int, int]]:
    return [
        (start, start + len(query))
        for start in range(0, len(text) - len(query) + 1)
        if text[start : start + len(query)] == query
    ]


def test_water_query_fixture_matches_citation_and_locates_exact_span() -> None:
    document = load_document_file(WATER_DOCUMENT)
    query = load_query_string_file(WATER_QUERY)
    payload = load_citation_payload_file(WATER_CITATION)
    assert isinstance(payload, dict)
    assert query == payload["quote"]

    result = locate_literal_citations(document, query, limit=10)
    assert result.document_content_hash == document.content_hash
    assert result.returned_count == 1
    assert result.truncated is False
    assert [(hit.start, hit.end) for hit in result.hits] == [(0, 19)]
    assert result.hits[0].status is VerificationStatus.EXACT_MATCH
    assert result.hits[0].reason_code == "exact_source_match"


def test_default_limit_truncates_at_one_hundred() -> None:
    document = Document(document_id="doc", text="a" * 101)
    result = locate_literal_citations(document, "a")
    assert result.returned_count == 100
    assert result.truncated is True


def test_limit_boundaries_and_overlap_truncation() -> None:
    document = Document(document_id="doc", text="aaaa")
    two = locate_literal_citations(document, "aa", limit=2)
    assert [(hit.start, hit.end) for hit in two.hits] == [(0, 2), (1, 3)]
    assert two.returned_count == 2
    assert two.truncated is True

    three = locate_literal_citations(document, "aa", limit=3)
    assert [(hit.start, hit.end) for hit in three.hits] == [
        (0, 2),
        (1, 3),
        (2, 4),
    ]
    assert three.returned_count == 3
    assert three.truncated is False


@pytest.mark.parametrize(
    "limit",
    [0, 1001, -1, True, False, 1.0, "2", None],
    ids=["zero", "too-large", "negative", "true", "false", "float", "string", "none"],
)
def test_rejects_invalid_limits(limit: object) -> None:
    document = Document(document_id="doc", text="a")
    with pytest.raises(RetrievalValidationError):
        locate_literal_citations(
            document,
            "a",
            limit=limit,  # type: ignore[arg-type]
        )


def test_empty_document_and_no_match_return_empty_success() -> None:
    for document, query in (
        (Document(document_id="empty", text=""), "a"),
        (Document(document_id="doc", text="abc"), "z"),
    ):
        result = locate_literal_citations(document, query)
        assert result.returned_count == 0
        assert result.truncated is False
        assert result.hits == ()
        assert result.all_exact is True


@pytest.mark.parametrize(
    ("text", "query"),
    [
        ("a  b a  b", "  "),
        ("a\r\nb\r\na", "\r\n"),
        ("😀a😀", "😀"),
        ("cafe\u0301 café", "cafe\u0301"),
        ("cafe\u0301 café", "café"),
        ("cafe\u0301 café", "cafe"),
        ("Привет, привет! Қазақ тілі. Қазақстан.", "Привет"),
        ("Привет, привет! Қазақ тілі. Қазақстан.", "привет"),
        ("Привет, привет! Қазақ тілі. Қазақстан.", "Қазақ"),
        ("Привет, привет! Қазақ тілі. Қазақстан.", "тілі"),
        ("ab a.*b", "a.*b"),
    ],
    ids=[
        "whitespace",
        "crlf",
        "emoji",
        "combining-nfd",
        "precomposed-nfc",
        "no-normalization",
        "russian-upper",
        "russian-lower",
        "kazakh",
        "kazakh-suffix",
        "literal-not-regex",
    ],
)
def test_literal_unicode_and_whitespace_offsets_are_unchanged(
    text: str,
    query: str,
) -> None:
    document = Document(document_id="doc", text=text)
    result = locate_literal_citations(document, query)
    assert [(hit.start, hit.end) for hit in result.hits] == _oracle(text, query)
    assert all(hit.status is VerificationStatus.EXACT_MATCH for hit in result.hits)


def test_consumption_is_bounded_to_limit_plus_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    document = Document(document_id="doc", text="a" * 10)
    source = iter_literal_citations(document, "a")
    consumed: list[int] = []

    def counted() -> object:
        for citation in source:
            consumed.append(citation.start)
            yield citation

    monkeypatch.setattr(
        locate_module,
        "iter_literal_citations",
        lambda *args, **kwargs: counted(),
    )
    result = locate_literal_citations(document, "a", limit=2)
    assert len(consumed) == 3
    assert result.returned_count == 2
    assert result.truncated is True


def test_unexpected_verifier_mismatch_is_reported_not_hidden(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    document = Document(document_id="doc", text="alpha")

    def mismatch(*args: object, **kwargs: object) -> CitationVerificationResult:
        return CitationVerificationResult(
            status=VerificationStatus.QUOTE_MISMATCH,
            reason_code="quoted_text_differs_from_source",
            message="forced mismatch",
        )

    monkeypatch.setattr(locate_module, "verify_citation", mismatch)
    result = locate_literal_citations(document, "alpha")
    assert result.returned_count == 1
    assert result.all_exact is False
    assert result.hits[0].status is VerificationStatus.QUOTE_MISMATCH
    assert result.hits[0].reason_code == "quoted_text_differs_from_source"


def test_query_loader_preserves_crlf_and_significant_whitespace(work_tmp: Path) -> None:
    query = "  line one\r\nline two\t"
    path = work_tmp / "query.json"
    path.write_text(json.dumps(query, ensure_ascii=False), encoding="utf-8")
    assert load_query_string_file(path) == query
    with pytest.raises(SerializationError):
        non_string = work_tmp / "object.json"
        non_string.write_text("{}", encoding="utf-8")
        load_query_string_file(non_string)


def test_result_serialization_is_safe_and_minimal() -> None:
    document_id_sentinel = "DOC_ID_SENTINEL"
    title_sentinel = "TITLE_SENTINEL"
    quote_sentinel = "QUOTE_SENTINEL"
    source_sentinel = "SOURCE_SENTINEL"
    document = Document(
        document_id=document_id_sentinel,
        title=title_sentinel,
        text=f"prefix {quote_sentinel} {source_sentinel} suffix",
    )
    result = locate_literal_citations(document, quote_sentinel)
    payload = result.to_dict()
    assert set(payload) == {
        "document_content_hash",
        "offset_convention",
        "returned_count",
        "truncated",
        "hits",
    }
    assert set(payload["hits"][0]) == {"start", "end", "status", "reason_code"}
    serialized = json.dumps(payload, ensure_ascii=True)
    for sentinel in (
        document_id_sentinel,
        title_sentinel,
        quote_sentinel,
        source_sentinel,
    ):
        assert sentinel not in serialized
