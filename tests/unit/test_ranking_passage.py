"""Unit tests for best-passage span selection in bounded lexical ranking."""

from __future__ import annotations

import pytest

from tekmerion import Document
from tekmerion.corpus import DocumentCorpus
from tekmerion.exceptions import RetrievalValidationError
from tekmerion.ranking import (
    DEFAULT_SPAN_SELECTION,
    MAX_PASSAGE_CANDIDATES,
    PASSAGE_MAX_TOKENS,
    SPAN_SELECTIONS,
    rank_corpus,
)

# The earliest token ("silicon" at offset 0) is not where the query terms
# co-occur; the relevant passage begins much later in the document.
SILICON_TEXT = ("silicon is a chemical element. " * 3) + (
    "The refractive index of silicon at 550 nm is 3.88."
)


def silicon_corpus() -> DocumentCorpus:
    return DocumentCorpus([Document(document_id="d", text=SILICON_TEXT, version_id="v1")])


def test_default_span_selection_is_best_passage() -> None:
    assert DEFAULT_SPAN_SELECTION == "best_passage"
    result = rank_corpus(silicon_corpus(), "silicon refractive index")
    assert result.span_selection == "best_passage"


def test_best_passage_selects_co_occurring_terms_not_earliest_token() -> None:
    result = rank_corpus(silicon_corpus(), "silicon refractive index")
    hit = result.hits[0]
    passage = SILICON_TEXT[hit.start : hit.end]
    assert passage == "refractive index of silicon"
    assert hit.distinct_query_tokens == 3
    assert hit.passage_token_count == 4
    # The defect being fixed: the earliest token was reported instead.
    assert (hit.start, hit.end) != (0, 7)


def test_earliest_token_reproduces_previous_behaviour() -> None:
    result = rank_corpus(
        silicon_corpus(), "silicon refractive index", span_selection="earliest_token"
    )
    hit = result.hits[0]
    assert (hit.start, hit.end) == (0, 7)
    assert SILICON_TEXT[hit.start : hit.end] == "silicon"
    assert hit.distinct_query_tokens == 1
    assert hit.passage_token_count == 1


def test_span_selection_does_not_change_scores_or_order() -> None:
    best = rank_corpus(silicon_corpus(), "silicon refractive index")
    earliest = rank_corpus(
        silicon_corpus(), "silicon refractive index", span_selection="earliest_token"
    )
    assert [hit.score for hit in best.hits] == [hit.score for hit in earliest.hits]
    assert [hit.ordinal for hit in best.hits] == [hit.ordinal for hit in earliest.hits]


def test_passage_prefers_greater_distinct_coverage_over_earlier_position() -> None:
    text = "alpha filler filler filler beta gamma"
    corpus = DocumentCorpus([Document(document_id="d", text=text, version_id="v1")])
    hit = rank_corpus(corpus, "alpha beta gamma").hits[0]
    assert text[hit.start : hit.end] == "alpha filler filler filler beta gamma"
    assert hit.distinct_query_tokens == 3


def test_passage_prefers_tightest_window_when_coverage_is_equal() -> None:
    text = "alpha beta filler filler filler beta"
    corpus = DocumentCorpus([Document(document_id="d", text=text, version_id="v1")])
    hit = rank_corpus(corpus, "alpha beta").hits[0]
    assert text[hit.start : hit.end] == "alpha beta"
    assert hit.distinct_query_tokens == 2
    assert hit.passage_token_count == 2


def test_single_token_query_keeps_tight_span() -> None:
    corpus = DocumentCorpus([Document(document_id="d", text="alpha beta gamma", version_id="v1")])
    hit = rank_corpus(corpus, "beta").hits[0]
    assert corpus.documents[0].text[hit.start : hit.end] == "beta"
    assert hit.distinct_query_tokens == 1
    assert hit.passage_token_count == 1


def test_passage_span_respects_token_horizon() -> None:
    filler = " ".join(f"filler{i}" for i in range(PASSAGE_MAX_TOKENS + 10))
    text = f"alpha {filler} beta"
    corpus = DocumentCorpus([Document(document_id="d", text=text, version_id="v1")])
    hit = rank_corpus(corpus, "alpha beta").hits[0]
    # "beta" lies beyond the horizon from the "alpha" occurrence, so the
    # window cannot cover both tokens and must not silently claim coverage.
    assert hit.distinct_query_tokens == 1
    assert hit.passage_token_count <= PASSAGE_MAX_TOKENS


def test_span_units_follow_the_selected_passage() -> None:
    text = "Қазақ әдебиеті, Қазақстан."
    corpus = DocumentCorpus([Document(document_id="d", text=text, version_id="v1")])
    hit = rank_corpus(corpus, "Қазақ әдебиеті").hits[0]
    assert text[hit.start : hit.end] == "Қазақ әдебиеті"
    assert hit.span["codepoint"] == (hit.start, hit.end)
    assert hit.span["utf8-byte"][0] == len(text[: hit.start].encode("utf-8"))
    assert hit.span["utf8-byte"][1] == len(text[: hit.end].encode("utf-8"))


def test_envelope_reports_span_selection_provenance() -> None:
    payload = rank_corpus(silicon_corpus(), "silicon refractive index").to_dict()
    assert payload["span_selection"] == "best_passage"
    assert payload["scoring"]["span_selection"] == "best_passage"
    assert payload["scoring"]["passage_max_tokens"] == PASSAGE_MAX_TOKENS
    assert payload["hits"][0]["span_selection"] == "best_passage"
    # No source text or quote is ever echoed.
    assert "refractive index of silicon" not in str(payload)


def test_span_selection_validation() -> None:
    corpus = silicon_corpus()
    for bad in ("", "BEST_PASSAGE", "passage", None, 1, True):
        with pytest.raises(RetrievalValidationError):
            rank_corpus(corpus, "silicon", span_selection=bad)
    for good in SPAN_SELECTIONS:
        assert rank_corpus(corpus, "silicon", span_selection=good).span_selection == good


def test_excessive_query_occurrences_are_rejected_not_sampled() -> None:
    text = " ".join("alpha" for _ in range(MAX_PASSAGE_CANDIDATES + 1))
    corpus = DocumentCorpus([Document(document_id="d", text=text, version_id="v1")])
    with pytest.raises(RetrievalValidationError):
        rank_corpus(corpus, "alpha")
    # The bounded fallback remains available and deterministic.
    fallback = rank_corpus(corpus, "alpha", span_selection="earliest_token")
    assert (fallback.hits[0].start, fallback.hits[0].end) == (0, 5)


def test_best_passage_is_deterministic() -> None:
    corpus = silicon_corpus()
    first = rank_corpus(corpus, "silicon refractive index").to_json()
    second = rank_corpus(corpus, "silicon refractive index").to_json()
    assert first == second
