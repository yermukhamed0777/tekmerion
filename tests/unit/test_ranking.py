"""Unit tests for bounded deterministic lexical ranking."""

from __future__ import annotations

import hashlib
import json
import math

import pytest

from tekmerion import Document
from tekmerion.corpus import DocumentCorpus
from tekmerion.exceptions import RetrievalValidationError
from tekmerion.ranking import (
    DEFAULT_LIMIT,
    K1,
    MAX_LIMIT,
    RANKING_KIND,
    RANKING_SCHEMA_VERSION,
    B,
    rank_corpus,
    rank_metrics,
)


def make_corpus(documents: list[tuple[str, str]] | None = None) -> DocumentCorpus:
    entries = documents or [
        ("doc-en-0", "alpha beta gamma. alpha"),
        ("doc-en-1", "alpha alpha alpha delta."),
        ("doc-kk-0", "Қазақ әдебиеті, Қазақстан."),
        ("doc-ru-0", "Привет мир, привет."),
    ]
    return DocumentCorpus(
        Document(document_id=document_id, text=text, version_id="v1")
        for document_id, text in entries
    )


def test_ranking_is_deterministic_and_ordered_by_bm25() -> None:
    corpus = make_corpus()
    first = rank_corpus(corpus, "alpha")
    second = rank_corpus(corpus, "alpha")
    assert first.to_dict() == second.to_dict()
    assert first.to_json() == second.to_json()
    assert [hit.ordinal for hit in first.hits[:2]] == [1, 0]
    assert first.hits[0].score > first.hits[1].score
    assert first.hits[0].document_id == "doc-en-1"
    assert first.truncated is False
    assert first.total_hits == 2


def test_scores_match_independent_bm25_calculation() -> None:
    corpus = make_corpus()
    result = rank_corpus(corpus, "alpha")
    documents = corpus.documents
    n = len(documents)
    df = 2
    idf = math.log(1.0 + (n - df + 0.5) / (df + 0.5))
    average = sum(len(text.split()) for _, text in [("", doc.text) for doc in documents]) / n
    scores = {}
    for ordinal, document in enumerate(documents):
        tokens = [token.casefold() for token in document.text.split()]
        tokens = [token.strip(".,") for token in tokens]
        frequency = tokens.count("alpha")
        if not frequency:
            continue
        denominator = frequency + K1 * (1.0 - B + B * len(tokens) / average)
        scores[ordinal] = idf * (frequency * (K1 + 1.0)) / denominator
    for hit in result.hits:
        if hit.ordinal in scores:
            assert hit.score == pytest.approx(scores[hit.ordinal])


def test_multilingual_queries_and_original_unicode_offsets() -> None:
    corpus = make_corpus()
    kk = rank_corpus(corpus, "ҚАЗАҚ")
    assert [hit.ordinal for hit in kk.hits] == [2]
    hit = kk.hits[0]
    assert hit.start == 0 and hit.end == 5
    assert hit.span["codepoint"] == (0, 5)
    assert hit.span["utf8-byte"] == (0, 10)
    assert hit.span["utf16-unit"] == (0, 5)
    assert corpus.documents[2].text[hit.start : hit.end] == "Қазақ"
    ru = rank_corpus(corpus, "привет")
    assert [hit.ordinal for hit in ru.hits] == [3]
    assert ru.hits[0].start == 0


def test_ties_are_broken_by_ordinal_and_offsets() -> None:
    corpus = make_corpus(
        [("first", "same words"), ("second", "same words"), ("third", "same words")]
    )
    result = rank_corpus(corpus, "same", limit=10)
    assert [hit.ordinal for hit in result.hits] == [0, 1, 2]
    assert len({hit.score for hit in result.hits}) == 1
    assert result.total_hits == 3
    assert result.truncated is False


def test_limit_validation_and_truncation() -> None:
    corpus = make_corpus()
    limited = rank_corpus(corpus, "alpha", limit=1)
    assert len(limited.hits) == 1
    assert limited.total_hits == 2
    assert limited.truncated is True
    assert rank_corpus(corpus, "alpha", limit=MAX_LIMIT).hits[0].ordinal == 1
    for bad in (0, -1, MAX_LIMIT + 1, True, "2", 1.5):
        with pytest.raises(RetrievalValidationError):
            rank_corpus(corpus, "alpha", limit=bad)


def test_query_and_corpus_validation() -> None:
    corpus = make_corpus()
    for bad in ("", "   ", "!!!", "\ud800", 3, None):
        with pytest.raises(RetrievalValidationError):
            rank_corpus(corpus, bad)
    with pytest.raises(RetrievalValidationError):
        rank_corpus("not-a-corpus", "alpha")
    empty = DocumentCorpus([Document(document_id="empty", text="!!!")])
    with pytest.raises(RetrievalValidationError):
        rank_corpus(empty, "alpha")


def test_result_envelope_has_provenance_and_no_raw_text() -> None:
    corpus = make_corpus()
    query = "alpha"
    result = rank_corpus(corpus, query)
    payload = result.to_dict()
    assert payload["schema_version"] == RANKING_SCHEMA_VERSION
    assert payload["kind"] == RANKING_KIND
    assert payload["corpus_snapshot_id"] == corpus.snapshot_id
    assert payload["query_sha256"] == hashlib.sha256(query.encode("utf-8")).hexdigest()
    assert payload["query_token_count"] == 1
    assert payload["scoring"]["method"] == "bm25"
    assert payload["scoring"]["k1"] == K1
    assert payload["scoring"]["b"] == B
    assert "alpha" not in json.dumps(payload, ensure_ascii=False)
    for hit in payload["hits"]:
        assert "text" not in hit and "quote" not in hit
    assert json.loads(result.to_json()) == payload


def test_rank_metrics_are_objective_and_handle_undefined_recall() -> None:
    metrics = rank_metrics([1, 0, 2], [1, 2], k=2)
    assert metrics["precision_at_k"] == pytest.approx(0.5)
    assert metrics["recall_at_k"] == pytest.approx(0.5)
    assert metrics["reciprocal_rank"] == 1.0
    three = rank_metrics([1, 0, 2], [1, 2], k=3)
    assert three["precision_at_k"] == pytest.approx(2 / 3)
    assert three["recall_at_k"] == 1.0
    assert rank_metrics([0, 1], [], k=2)["recall_at_k"] is None
    assert rank_metrics([0, 1], [1], k=2)["reciprocal_rank"] == 0.5
    assert rank_metrics([0, 1], [1, 2], k=2)["reciprocal_rank"] == 0.5
    for bad in (0, -1, True, 1.5):
        with pytest.raises(RetrievalValidationError):
            rank_metrics([0], [0], k=bad)


def test_default_limit_is_bounded() -> None:
    assert 1 <= DEFAULT_LIMIT <= MAX_LIMIT
    assert rank_corpus(make_corpus(), "alpha").limit == DEFAULT_LIMIT


def test_ranked_hit_span_is_deeply_immutable() -> None:
    result = rank_corpus(make_corpus(), "alpha")
    hit = result.hits[0]
    with pytest.raises(TypeError):
        hit.span["codepoint"] = (0, 1)  # type: ignore[index]
    with pytest.raises(AttributeError):
        hit.span["codepoint"].append(2)  # type: ignore[attr-defined]
    assert isinstance(hit.span["codepoint"], tuple)


def test_ranked_api_is_exported_at_top_level() -> None:
    import tekmerion

    expected = {
        "DEFAULT_SPAN_SELECTION",
        "DEFAULT_WINDOW_CODEPOINTS",
        "MAX_WINDOW_CODEPOINTS",
        "MIN_WINDOW_CODEPOINTS",
        "RANKING_KIND",
        "RANKING_SCHEMA_VERSION",
        "SPAN_SELECTIONS",
        "RankedHit",
        "RankedSearchResult",
        "rank_corpus",
        "rank_metrics",
    }
    assert expected <= set(tekmerion.__all__)
    for name in expected:
        assert getattr(tekmerion, name) is not None


def test_ranked_hit_serialization_preserves_span_shape() -> None:
    result = rank_corpus(make_corpus(), "alpha")
    payload = result.to_dict()
    for hit in payload["hits"]:
        for values in hit["span"].values():
            assert isinstance(values, list)
            assert values == [int(v) for v in values]
    assert json.loads(result.to_json()) == payload
