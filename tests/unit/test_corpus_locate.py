"""Tests for bounded literal search across a version-aware corpus."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

import tekmerion.locate as locate_module
from tekmerion import (
    CitationVerificationResult,
    Document,
    DocumentCorpus,
    VerificationStatus,
    locate_corpus,
)
from tekmerion.exceptions import RetrievalValidationError


def synthetic_corpus() -> DocumentCorpus:
    return DocumentCorpus(
        (
            Document(document_id="A", version_id="v1", text="aaaa"),
            Document(document_id="A", version_id="v2", text="baa"),
            Document(document_id="B", version_id="v1", text="aaaa"),
        )
    )


def test_overlapping_hits_source_order_limits_and_truncation() -> None:
    corpus = synthetic_corpus()
    limited = locate_corpus(corpus, "aa", limit=3)
    assert limited.snapshot_id == corpus.snapshot_id
    assert limited.returned_count == 3
    assert limited.truncated is True
    assert limited.all_exact is True
    assert [hit.document_ordinal for hit in limited.hits] == [0, 0, 0]
    assert [(hit.start, hit.end) for hit in limited.hits] == [(0, 2), (1, 3), (2, 4)]
    assert all(hit.status is VerificationStatus.EXACT_MATCH for hit in limited.hits)

    four = locate_corpus(corpus, "aa", limit=4)
    assert four.returned_count == 4
    assert four.truncated is True
    assert (
        four.hits[-1].document_ordinal,
        four.hits[-1].start,
        four.hits[-1].end,
    ) == (1, 1, 3)

    seven = locate_corpus(corpus, "aa", limit=7)
    assert seven.returned_count == 7
    assert seven.truncated is False
    assert [hit.document_ordinal for hit in seven.hits] == [0, 0, 0, 1, 2, 2, 2]
    assert [(hit.start, hit.end) for hit in seven.hits] == [
        (0, 2),
        (1, 3),
        (2, 4),
        (1, 3),
        (0, 2),
        (1, 3),
        (2, 4),
    ]
    assert corpus.documents[0].content_hash == corpus.documents[2].content_hash
    assert seven.hits[0].document_content_hash == seven.hits[4].document_content_hash
    assert seven.hits[0].document_ordinal != seven.hits[4].document_ordinal

    default = locate_corpus(corpus, "aa")
    assert default.returned_count == 7
    assert default.truncated is False


def test_query_and_limit_are_validated_even_for_empty_corpus() -> None:
    empty = DocumentCorpus(())
    assert locate_corpus(empty, "x").to_dict() == {
        "snapshot_id": empty.snapshot_id,
        "offset_convention": (
            "zero-based Unicode code-point offsets with an exclusive end boundary"
        ),
        "returned_count": 0,
        "truncated": False,
        "hits": [],
    }
    whitespace = locate_corpus(empty, "   ")
    assert whitespace.returned_count == 0
    assert whitespace.truncated is False
    with pytest.raises(RetrievalValidationError):
        locate_corpus(empty, "")
    with pytest.raises(RetrievalValidationError):
        locate_corpus(empty, "\ud800")
    for limit in (0, 1001, -1, True, 1.0, "2", None):
        with pytest.raises(RetrievalValidationError):
            locate_corpus(empty, "x", limit=limit)  # type: ignore[arg-type]
    with pytest.raises(RetrievalValidationError):
        locate_corpus("not-a-corpus", "x")  # type: ignore[arg-type]


def test_quote_split_between_documents_is_not_joined() -> None:
    corpus = DocumentCorpus(
        (
            Document(document_id="A", text="ab"),
            Document(document_id="B", text="cd"),
        )
    )
    result = locate_corpus(corpus, "bc")
    assert result.returned_count == 0
    assert result.truncated is False
    assert result.hits == ()


def test_whitespace_query_is_not_trimmed() -> None:
    corpus = DocumentCorpus((Document(document_id="A", text="a a"),))
    result = locate_corpus(corpus, " ")
    assert [(hit.start, hit.end) for hit in result.hits] == [(1, 2)]
    assert locate_corpus(corpus, "  ").returned_count == 0


@pytest.mark.parametrize(
    ("text", "query"),
    [
        ("a\r\nb\r\na", "\r\n"),
        ("😀a😀", "😀"),
        ("cafe\u0301 café", "cafe\u0301"),
        ("cafe\u0301 café", "café"),
        ("Привет, привет! Қазақ тілі. Қазақстан.", "привет"),
        ("Привет, привет! Қазақ тілі. Қазақстан.", "Қазақ"),
        ("ab a.*b", "a.*b"),
    ],
    ids=[
        "crlf",
        "emoji",
        "combining-mark",
        "precomposed",
        "russian",
        "kazakh",
        "literal-regex-characters",
    ],
)
def test_unicode_and_crlf_offsets_are_document_local(
    text: str,
    query: str,
) -> None:
    corpus = DocumentCorpus((Document(document_id="doc", text=text),))
    result = locate_corpus(corpus, query)
    expected = [
        (start, start + len(query))
        for start in range(0, len(text) - len(query) + 1)
        if text[start : start + len(query)] == query
    ]
    assert [(hit.document_ordinal, hit.start, hit.end) for hit in result.hits] == [
        (0, start, end) for start, end in expected
    ]


def test_global_candidate_consumption_is_bounded_and_lazy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    corpus = synthetic_corpus()
    real_iterator = locate_module.iter_literal_citations
    touched: list[tuple[str, str]] = []
    candidate_count = 0

    def counted(document: Document, quote: str) -> object:
        nonlocal candidate_count
        touched.append((document.document_id, document.version_id))
        for citation in real_iterator(document, quote):
            candidate_count += 1
            yield citation

    monkeypatch.setattr(
        locate_module,
        "iter_literal_citations",
        lambda document, quote: counted(document, quote),
    )
    limited = locate_corpus(corpus, "aa", limit=3)
    assert candidate_count == 4
    assert touched == [("A", "v1"), ("A", "v2")]
    assert limited.returned_count == 3
    assert limited.truncated is True

    touched.clear()
    candidate_count = 0
    complete = locate_corpus(corpus, "aa", limit=7)
    assert candidate_count == 7
    assert touched == [("A", "v1"), ("A", "v2"), ("B", "v1")]
    assert complete.returned_count == 7
    assert complete.truncated is False


def test_stale_version_is_reported_not_hidden(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    corpus = synthetic_corpus()
    real_iterator = locate_module.iter_literal_citations

    def stale(document: Document, quote: str) -> object:
        for citation in real_iterator(document, quote):
            yield replace(citation, document_version="stale")

    monkeypatch.setattr(locate_module, "iter_literal_citations", stale)
    result = locate_corpus(corpus, "aa", limit=1)
    assert result.all_exact is False
    assert result.hits[0].status is VerificationStatus.VERSION_MISMATCH
    assert result.hits[0].reason_code == "document_version_mismatch"


def test_forced_verifier_mismatch_is_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    corpus = synthetic_corpus()

    def forced(*args: object, **kwargs: object) -> CitationVerificationResult:
        return CitationVerificationResult(
            status=VerificationStatus.QUOTE_MISMATCH,
            reason_code="quoted_text_differs_from_source",
            message="forced mismatch",
        )

    monkeypatch.setattr(locate_module, "verify_citation", forced)
    result = locate_corpus(corpus, "aa", limit=1)
    assert result.all_exact is False
    assert result.hits[0].status is VerificationStatus.QUOTE_MISMATCH
    assert result.hits[0].reason_code == "quoted_text_differs_from_source"


def test_result_and_errors_do_not_leak_query_text_or_identity() -> None:
    sentinel = "CORPUS_LOCATE_SENTINEL"
    query = "QUERY_SENTINEL"
    document = Document(
        document_id=f"doc-{sentinel}",
        version_id=f"v-{sentinel}",
        title=f"title-{sentinel}",
        text=f"source-{sentinel} {query}",
    )
    corpus = DocumentCorpus((document,))
    result = locate_corpus(corpus, query)
    assert result.returned_count == 1
    assert result.all_exact is True
    serialized = json.dumps(result.to_dict(), ensure_ascii=True)
    for value in (query, sentinel):
        assert value not in serialized
        assert value not in repr(result)
    assert set(result.to_dict()) == {
        "snapshot_id",
        "offset_convention",
        "returned_count",
        "truncated",
        "hits",
    }
    assert set(result.to_dict()["hits"][0]) == {
        "document_ordinal",
        "document_content_hash",
        "start",
        "end",
        "status",
        "reason_code",
    }

    with pytest.raises(RetrievalValidationError) as excinfo:
        locate_corpus(corpus, query, limit=0)
    assert query not in str(excinfo.value)
    with pytest.raises(RetrievalValidationError) as excinfo:
        locate_corpus(corpus, f"{query}\ud800")
    assert query not in str(excinfo.value)
