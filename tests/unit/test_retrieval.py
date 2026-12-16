"""Tests for exact single-document literal citation retrieval."""

from __future__ import annotations

from dataclasses import replace
from itertools import product

import pytest

from tekmerion import (
    Document,
    RetrievalValidationError,
    VerificationStatus,
    iter_literal_citations,
    verify_citation,
)


def _oracle_matches(text: str, quote: str) -> list[tuple[int, int]]:
    return [
        (start, start + len(quote))
        for start in range(0, len(text) - len(quote) + 1)
        if text[start : start + len(quote)] == quote
    ]


def _bounds(document: Document, quote: str) -> list[tuple[int, int]]:
    return [(citation.start, citation.end) for citation in iter_literal_citations(document, quote)]


def test_overlapping_occurrences_advance_by_one_code_point() -> None:
    document = Document(document_id="doc", version_id="v1", text="aaaa")
    citations = list(iter_literal_citations(document, "aa"))
    assert [(citation.start, citation.end) for citation in citations] == [
        (0, 2),
        (1, 3),
        (2, 4),
    ]
    assert all(citation.quote == "aa" for citation in citations)
    assert all(citation.document_id == document.document_id for citation in citations)
    assert all(citation.document_version == document.version_id for citation in citations)
    assert all(citation.document_hash == document.content_hash for citation in citations)
    assert all(citation.end - citation.start == len("aa") for citation in citations)


@pytest.mark.parametrize(
    ("text", "quote", "expected"),
    [
        ("aa", "aa", [(0, 2)]),
        ("abc", "c", [(2, 3)]),
        ("abc", "abcd", []),
        ("a,b!a.", "a", [(0, 1), (4, 5)]),
        ("a,\tb!", ",", [(1, 2)]),
    ],
    ids=["exact", "end-boundary", "longer", "punctuation", "tab"],
)
def test_boundaries_punctuation_and_longer_queries(
    text: str,
    quote: str,
    expected: list[tuple[int, int]],
) -> None:
    assert _bounds(Document(document_id="doc", text=text), quote) == expected


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        ("a  b a  b", "  "),
        ("a\r\nb\r\na", "\r\n"),
        ("a\r\nb\r\na", "a"),
        ("😀a😀", "😀"),
        ("cafe\u0301 café", "cafe\u0301"),
        ("cafe\u0301 café", "café"),
        ("cafe\u0301 café", "cafe"),
        ("a A a", "a"),
        ("a A a", "A"),
        ("Привет, привет! Қазақ тілі. Қазақстан.", "Привет"),
        ("Привет, привет! Қазақ тілі. Қазақстан.", "привет"),
        ("Привет, привет! Қазақ тілі. Қазақстан.", "Қазақ"),
        ("Привет, привет! Қазақ тілі. Қазақстан.", "тілі"),
        ("ab a.*b", "a.*b"),
    ],
    ids=[
        "whitespace",
        "crlf",
        "crlf-document",
        "emoji",
        "combining-nfd",
        "precomposed-nfc",
        "no-normalization",
        "case-lower",
        "case-upper",
        "russian-upper",
        "russian-lower",
        "kazakh",
        "kazakh-suffix",
        "literal-not-regex",
    ],
)
def test_unicode_whitespace_and_literal_queries(text: str, quote: str) -> None:
    document = Document(document_id="doc", text=text)
    expected = _oracle_matches(text, quote)
    assert _bounds(document, quote) == expected


def test_nfc_and_nfd_queries_remain_distinct() -> None:
    document = Document(document_id="doc", text="cafe\u0301 café")
    assert _bounds(document, "cafe\u0301") == [(0, 5)]
    assert _bounds(document, "café") == [(6, 10)]
    assert _bounds(document, "cafe") == [(0, 4)]


def test_empty_document_and_no_occurrence_yield_nothing() -> None:
    assert list(iter_literal_citations(Document(document_id="empty", text=""), "a")) == []
    assert list(iter_literal_citations(Document(document_id="doc", text="abc"), "z")) == []
    assert (
        list(
            iter_literal_citations(
                Document(document_id="doc", text="abc"),
                "abcd",
            )
        )
        == []
    )


def test_exhaustive_two_character_alphabet_against_slice_oracle() -> None:
    alphabet = "ab"
    strings = [
        "".join(chars) for length in range(0, 6) for chars in product(alphabet, repeat=length)
    ]
    queries = [
        "".join(chars) for length in range(1, 5) for chars in product(alphabet, repeat=length)
    ]
    for text in strings:
        document = Document(document_id="doc", version_id="v1", text=text)
        for quote in queries:
            expected = _oracle_matches(text, quote)
            citations = list(iter_literal_citations(document, quote))
            assert [(citation.start, citation.end) for citation in citations] == expected
            for citation in citations:
                assert citation.document_id == document.document_id
                assert citation.document_version == document.version_id
                assert citation.document_hash == document.content_hash
                assert citation.quote == quote
                assert text[citation.start : citation.end] == quote
                assert verify_citation(document, citation).status is VerificationStatus.EXACT_MATCH


def test_changed_quote_version_only_and_hash_only_negative_controls() -> None:
    document = Document(
        document_id="doc",
        version_id="v1",
        text="alpha beta",
    )
    citation = next(iter_literal_citations(document, "alpha"))
    changed_quote = replace(citation, quote="alphx")
    assert verify_citation(document, changed_quote).status is VerificationStatus.QUOTE_MISMATCH

    version_only = Document(
        document_id=document.document_id,
        version_id="v2",
        text=document.text,
    )
    assert verify_citation(version_only, citation).status is VerificationStatus.VERSION_MISMATCH

    hash_only = Document(
        document_id=document.document_id,
        version_id=document.version_id,
        text=document.text + " changed",
    )
    assert verify_citation(hash_only, citation).status is VerificationStatus.VERSION_MISMATCH


@pytest.mark.parametrize("document", [None, "not a document", 5, {"text": "abc"}])
def test_rejects_invalid_document_types(document: object) -> None:
    with pytest.raises(RetrievalValidationError):
        iter_literal_citations(document, "a")  # type: ignore[arg-type]


@pytest.mark.parametrize("quote", [None, 5, b"a", [], "", 1.5])
def test_rejects_invalid_quotes(quote: object) -> None:
    document = Document(document_id="doc", text="abc")
    with pytest.raises(RetrievalValidationError):
        iter_literal_citations(document, quote)  # type: ignore[arg-type]


@pytest.mark.parametrize("field", ["document_id", "version_id"])
@pytest.mark.parametrize("surrogate", ["\ud800", "\udc00"], ids=["high", "low"])
def test_rejects_unencodable_identifiers_without_echo(
    field: str,
    surrogate: str,
) -> None:
    identity = f"id-{surrogate}-IDMARKER"
    source = "source-TEXTMARKER"
    fields: dict[str, object] = {
        "document_id": "doc",
        "version_id": "v1",
        "text": source,
    }
    fields[field] = identity
    document = Document(**fields)  # type: ignore[arg-type]
    with pytest.raises(RetrievalValidationError) as excinfo:
        iter_literal_citations(document, "source")
    message = str(excinfo.value)
    assert identity not in message
    assert "IDMARKER" not in message
    assert source not in message
    assert "TEXTMARKER" not in message


@pytest.mark.parametrize("surrogate", ["\ud800", "\udc00"], ids=["high", "low"])
def test_rejects_unencodable_query_without_echo(surrogate: str) -> None:
    query = f"q-{surrogate}-QUERYMARKER"
    source = "source-TEXTMARKER"
    document = Document(document_id="doc", text=source)
    with pytest.raises(RetrievalValidationError) as excinfo:
        iter_literal_citations(document, query)
    message = str(excinfo.value)
    assert query not in message
    assert "QUERYMARKER" not in message
    assert source not in message
    assert "TEXTMARKER" not in message


class CountingText(str):
    """String subclass that counts str.find calls."""

    find_calls = 0

    def find(self, sub: str, start: int = 0) -> int:
        CountingText.find_calls += 1
        return super().find(sub, start)


def test_consuming_first_hit_is_lazy_about_later_hits() -> None:
    CountingText.find_calls = 0
    document = Document(
        document_id="doc",
        version_id="v1",
        text=CountingText("a" * 50),
    )
    iterator = iter_literal_citations(document, "a")
    assert CountingText.find_calls == 0
    first = next(iterator)
    assert (first.start, first.end) == (0, 1)
    assert CountingText.find_calls == 1


def test_whitespace_only_query_is_not_trimmed() -> None:
    document = Document(document_id="doc", text="a  b a  b")
    assert _bounds(document, "  ") == [(1, 3), (6, 8)]
