"""Adversarial tests for code-point-exact windowed passage localisation."""

from __future__ import annotations

import time

import pytest

from tekmerion import Document
from tekmerion.citations.verification import VerificationStatus
from tekmerion.corpus import DocumentCorpus
from tekmerion.exceptions import RetrievalValidationError
from tekmerion.passage_ranking import (
    DEFAULT_WINDOW_CODEPOINTS,
    MAX_PASSAGE_CANDIDATES,
    MAX_WINDOW_CODEPOINTS,
    MIN_WINDOW_CODEPOINTS,
    PASSAGE_MAX_TOKENS,
    TokenSpan,
    earliest_matching_token,
    idf_weights,
    scan_token_spans,
    select_best_passage,
    span_units_for_document,
    validate_window_codepoints,
)
from tekmerion.ranking import rank_corpus
from tekmerion.span_units import verify_offset_span

UNITS = ("codepoint", "utf8-byte", "utf16-unit")


def corpus_of(text: str) -> DocumentCorpus:
    return DocumentCorpus([Document(document_id="d", text=text, version_id="v1")])


def test_scan_token_spans_keeps_raw_code_point_offsets() -> None:
    text = "İstanbul Straße"
    spans = scan_token_spans(text)
    assert [span.raw for span in spans] == ["İstanbul", "Straße"]
    for span in spans:
        assert text[span.start_cp : span.end_cp] == span.raw
        assert span.folded == span.raw.casefold()
    # The trap: folded text is longer than the raw text, so folded offsets are
    # not interchangeable with raw offsets.
    assert len(text.casefold()) > len(text)


def test_scan_token_spans_rejects_non_strings() -> None:
    with pytest.raises(RetrievalValidationError):
        scan_token_spans(3)  # type: ignore[arg-type]


def test_idf_weights_prefers_rare_terms() -> None:
    weights = idf_weights({"rare": 1, "common": 9}, 10, ("rare", "common", "absent"))
    assert weights["rare"] > weights["common"] > 0.0
    assert weights["absent"] > weights["rare"]


def test_title_decoy_is_skipped_for_the_dense_passage() -> None:
    text = (
        "silicon\n\n"
        "This handbook article surveys chemical elements in general terms and "
        "collects unrelated remarks about laboratory practice.\n\n"
        "The silicon refractive index at 550 nm is 3.48.\n"
    )
    hit = rank_corpus(corpus_of(text), "silicon refractive index").hits[0]
    assert hit.start > 80
    assert text[hit.start : hit.end] == "silicon refractive index"
    assert hit.distinct_query_tokens == 3


def test_unicode_length_changing_prefix_verifies_in_all_three_units() -> None:
    prefix = "İstanbul Straße Қазақ 🔬: "
    passage = "silicon refractive index n = 3.48 at 550 nm"
    text = prefix + "unrelated filler text before the passage. " + passage
    document = Document(document_id="d", text=text, version_id="v1")
    hit = rank_corpus(DocumentCorpus([document]), "silicon refractive index").hits[0]

    quote = text[hit.start : hit.end]
    assert quote == "silicon refractive index"
    assert passage.startswith(quote)
    assert hit.start >= len(prefix)
    # Raw offsets are recorded first; folded normalization never moves them.
    assert len(text.casefold()) > len(text)

    for unit in UNITS:
        start, end = hit.span[unit]
        verification = verify_offset_span(document, quote, unit=unit, start=start, end=end)
        assert verification.status is VerificationStatus.EXACT_MATCH
        assert verification.bounds.codepoint.start == hit.start
        assert verification.bounds.codepoint.end == hit.end


def test_span_units_for_document_matches_manual_encodings() -> None:
    text = "Қазақ әдебиеті 🔬 silicon refractive index"
    document = Document(document_id="d", text=text, version_id="v1")
    start = text.index("silicon")
    end = text.index("index") + len("index")
    units = span_units_for_document(document, start, end)
    assert units["codepoint"] == [start, end]
    assert units["utf8-byte"] == [
        len(text[:start].encode("utf-8")),
        len(text[:end].encode("utf-8")),
    ]
    assert units["utf16-unit"] == [
        len(text[:start].encode("utf-16-le")) // 2,
        len(text[:end].encode("utf-16-le")) // 2,
    ]


def test_span_units_for_document_requires_a_document() -> None:
    with pytest.raises(RetrievalValidationError):
        span_units_for_document("not-a-document", 0, 1)  # type: ignore[arg-type]


def test_earliest_matching_token_returns_first_occurrence() -> None:
    tokens = scan_token_spans("beta alpha beta")
    chosen = earliest_matching_token(tokens, ("alpha", "beta"))
    assert (chosen.start_cp, chosen.end_cp) == (0, 4)
    assert chosen.distinct_query_terms == 1
    with pytest.raises(RetrievalValidationError):
        earliest_matching_token(tokens, ("gamma",))


def test_select_best_passage_prefers_idf_coverage() -> None:
    text = "alpha filler filler filler beta gamma"
    tokens = scan_token_spans(text)
    weights = idf_weights({"alpha": 1, "beta": 1, "gamma": 1}, 5, ("alpha", "beta", "gamma"))
    chosen = select_best_passage(tokens, ("alpha", "beta", "gamma"), weights)
    assert text[chosen.start_cp : chosen.end_cp] == "alpha filler filler filler beta gamma"
    assert chosen.distinct_query_terms == 3
    assert chosen.passage_token_count == 6


def test_select_best_passage_respects_the_code_point_window() -> None:
    text = "alpha " + ("filler " * 20) + "beta"
    tokens = scan_token_spans(text)
    weights = idf_weights({}, 1, ("alpha", "beta"))
    narrow = select_best_passage(tokens, ("alpha", "beta"), weights, window_codepoints=64)
    assert narrow.distinct_query_terms == 1
    assert narrow.passage_token_count <= PASSAGE_MAX_TOKENS
    wide = select_best_passage(tokens, ("alpha", "beta"), weights, window_codepoints=4096)
    assert wide.distinct_query_terms == 2
    assert text[wide.start_cp : wide.end_cp].startswith("alpha")


def test_select_best_passage_requires_a_match() -> None:
    tokens = scan_token_spans("alpha beta")
    with pytest.raises(RetrievalValidationError):
        select_best_passage(tokens, ("gamma",), {"gamma": 1.0})


def test_select_best_passage_rejects_excessive_occurrences() -> None:
    tokens = [
        TokenSpan(raw="a", folded="a", start_cp=i, end_cp=i + 1)
        for i in range(MAX_PASSAGE_CANDIDATES + 1)
    ]
    with pytest.raises(RetrievalValidationError):
        select_best_passage(tokens, ("a",), {"a": 1.0})


@pytest.mark.parametrize(
    "value",
    [0, -1, MIN_WINDOW_CODEPOINTS - 1, MAX_WINDOW_CODEPOINTS + 1, True, "240", 240.0, None],
)
def test_window_codepoints_validation(value: object) -> None:
    with pytest.raises(RetrievalValidationError):
        validate_window_codepoints(value)
    with pytest.raises(RetrievalValidationError):
        rank_corpus(corpus_of("alpha beta"), "alpha", window_codepoints=value)


def test_window_codepoints_bounds_are_exposed_and_valid() -> None:
    assert validate_window_codepoints(MIN_WINDOW_CODEPOINTS) == MIN_WINDOW_CODEPOINTS
    assert validate_window_codepoints(MAX_WINDOW_CODEPOINTS) == MAX_WINDOW_CODEPOINTS
    assert MIN_WINDOW_CODEPOINTS <= DEFAULT_WINDOW_CODEPOINTS <= MAX_WINDOW_CODEPOINTS


def test_envelope_reports_the_window_and_never_echoes_text() -> None:
    text = "silicon is an element. The refractive index of silicon is 3.48."
    payload = rank_corpus(corpus_of(text), "silicon refractive index").to_dict()
    assert payload["passage_window_codepoints"] == DEFAULT_WINDOW_CODEPOINTS
    assert payload["scoring"]["passage_window_codepoints"] == DEFAULT_WINDOW_CODEPOINTS
    assert "refractive index of silicon" not in str(payload)


def test_narrow_window_is_deterministic_and_keeps_document_order() -> None:
    corpus = corpus_of("alpha beta gamma alpha beta gamma")
    first = rank_corpus(corpus, "alpha beta", window_codepoints=16)
    second = rank_corpus(corpus, "alpha beta", window_codepoints=16)
    assert first.to_json() == second.to_json()
    assert first.hits[0].passage_token_count <= 2


def test_no_match_abstains_without_hits() -> None:
    result = rank_corpus(corpus_of("alpha beta gamma"), "delta")
    assert result.total_hits == 0
    assert result.hits == ()
    assert result.truncated is False


def test_tied_windows_resolve_to_the_earliest_offsets() -> None:
    text = "alpha beta filler alpha beta"
    hit = rank_corpus(corpus_of(text), "alpha beta").hits[0]
    assert (hit.start, hit.end) == (0, 10)
    assert text[hit.start : hit.end] == "alpha beta"


def test_large_document_is_localised_in_linear_time() -> None:
    block = "silicon refractive index of the coating material "
    text = block * 1250
    assert len(text) >= 50_000
    occurrences = 3 * 1250
    assert occurrences <= MAX_PASSAGE_CANDIDATES
    corpus = corpus_of(text)
    started = time.perf_counter()
    result = rank_corpus(corpus, "silicon refractive index")
    elapsed = time.perf_counter() - started
    hit = result.hits[0]
    assert hit.distinct_query_tokens == 3
    assert hit.passage_token_count == 3
    assert text[hit.start : hit.end] == "silicon refractive index"
    assert elapsed < 1.0, f"passage ranking took {elapsed * 1000:.1f} ms"


def test_window_applies_to_the_first_matched_token() -> None:
    term = "材料" * 5
    with pytest.raises(RetrievalValidationError, match="no complete matching token"):
        rank_corpus(corpus_of(term), term, window_codepoints=8)
    exact = rank_corpus(corpus_of(term), term, window_codepoints=len(term))
    assert (exact.hits[0].start, exact.hits[0].end) == (0, len(term))


def test_oversized_match_does_not_hide_a_later_valid_passage() -> None:
    text = "long_identifier beta"
    result = rank_corpus(corpus_of(text), text, window_codepoints=8)
    hit = result.hits[0]
    assert text[hit.start : hit.end] == "beta"
