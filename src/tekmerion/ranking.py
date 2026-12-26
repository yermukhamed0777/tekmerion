"""Bounded deterministic lexical ranking over an immutable document corpus.

This is a local BM25-style backend. It proposes ordered candidates only; it
never assigns citation verification status, semantic support, or factual truth.
Query and corpus provenance are recorded by hashes, and original Unicode
code-point offsets are preserved for every reported hit.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal, cast

from tekmerion.corpus import DocumentCorpus
from tekmerion.exceptions import RetrievalValidationError
from tekmerion.passage_ranking import (
    DEFAULT_WINDOW_CODEPOINTS,
    MAX_PASSAGE_CANDIDATES,
    MAX_WINDOW_CODEPOINTS,
    MIN_WINDOW_CODEPOINTS,
    PASSAGE_MAX_TOKENS,
    earliest_matching_token,
    idf_weights,
    scan_token_spans,
    select_best_passage,
    span_units_for_document,
    validate_window_codepoints,
)

__all__ = [
    "DEFAULT_LIMIT",
    "DEFAULT_SPAN_SELECTION",
    "DEFAULT_WINDOW_CODEPOINTS",
    "MAX_LIMIT",
    "MAX_PASSAGE_CANDIDATES",
    "MAX_WINDOW_CODEPOINTS",
    "MIN_WINDOW_CODEPOINTS",
    "PASSAGE_MAX_TOKENS",
    "RANKING_KIND",
    "RANKING_SCHEMA_VERSION",
    "SPAN_SELECTIONS",
    "RankedHit",
    "RankedSearchResult",
    "rank_corpus",
    "rank_metrics",
]

RANKING_SCHEMA_VERSION = "1.2"
RANKING_KIND = "tekmerion.ranked_search"
DEFAULT_LIMIT = 10
MAX_LIMIT = 1000
K1 = 1.5
B = 0.75
TIE_DIGITS = 12
SPAN_SELECTIONS = ("best_passage", "earliest_token")
DEFAULT_SPAN_SELECTION = "best_passage"
SpanUnit = Literal["codepoint", "utf8-byte", "utf16-unit"]
SpanSelection = Literal["best_passage", "earliest_token"]


def _query_tokens(query: object) -> tuple[str, ...]:
    if not isinstance(query, str) or not query.strip():
        raise RetrievalValidationError("query must be a non-empty string.")
    try:
        query.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise RetrievalValidationError(
            "query contains a code point that is not UTF-8 encodable."
        ) from exc
    seen: set[str] = set()
    ordered: list[str] = []
    for span in scan_token_spans(query):
        if span.folded not in seen:
            seen.add(span.folded)
            ordered.append(span.folded)
    if not ordered:
        raise RetrievalValidationError("query has no Unicode word tokens.")
    return tuple(ordered)


def _validate_limit(limit: object) -> int:
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise RetrievalValidationError("limit must be an integer.")
    if not 1 <= limit <= MAX_LIMIT:
        raise RetrievalValidationError(f"limit must be between 1 and {MAX_LIMIT}.")
    return limit


def _validate_span_selection(span_selection: object) -> SpanSelection:
    if not isinstance(span_selection, str) or span_selection not in SPAN_SELECTIONS:
        raise RetrievalValidationError("span_selection must be 'best_passage' or 'earliest_token'.")
    return cast(SpanSelection, span_selection)


@dataclass(frozen=True)
class RankedHit:
    """One ranked candidate span from an original document."""

    ordinal: int
    document_id: str
    version_id: str
    content_hash: str
    start: int
    end: int
    score: float
    span: Mapping[str, Sequence[int]]
    span_selection: str = "earliest_token"
    distinct_query_tokens: int = 1
    passage_token_count: int = 1

    def __post_init__(self) -> None:
        frozen = {unit: tuple(values) for unit, values in self.span.items()}
        object.__setattr__(self, "span", MappingProxyType(frozen))

    def to_dict(self) -> dict[str, object]:
        return {
            "ordinal": self.ordinal,
            "document_id": self.document_id,
            "version_id": self.version_id,
            "content_hash": self.content_hash,
            "start": self.start,
            "end": self.end,
            "span": {
                "codepoint": list(self.span["codepoint"]),
                "utf8-byte": list(self.span["utf8-byte"]),
                "utf16-unit": list(self.span["utf16-unit"]),
            },
            "score": self.score,
            "span_selection": self.span_selection,
            "distinct_query_tokens": self.distinct_query_tokens,
            "passage_token_count": self.passage_token_count,
        }


@dataclass(frozen=True)
class RankedSearchResult:
    """Stable, safe result envelope for a bounded lexical ranking request."""

    snapshot_id: str
    query_sha256: str
    query_token_count: int
    limit: int
    total_hits: int
    truncated: bool
    hits: tuple[RankedHit, ...]
    span_selection: str = DEFAULT_SPAN_SELECTION
    passage_window_codepoints: int = DEFAULT_WINDOW_CODEPOINTS

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": RANKING_SCHEMA_VERSION,
            "kind": RANKING_KIND,
            "corpus_snapshot_id": self.snapshot_id,
            "query_sha256": self.query_sha256,
            "query_token_count": self.query_token_count,
            "limit": self.limit,
            "total_hits": self.total_hits,
            "truncated": self.truncated,
            "span_selection": self.span_selection,
            "passage_window_codepoints": self.passage_window_codepoints,
            "scoring": {
                "method": "bm25",
                "k1": K1,
                "b": B,
                "tie_break": [
                    "score rounded to 12 decimals descending",
                    "corpus ordinal ascending",
                    "start ascending",
                    "end ascending",
                ],
                "tokenization": "Unicode \\w+ with casefold; no normalization or stemming",
                "span_selection": self.span_selection,
                "passage_max_tokens": PASSAGE_MAX_TOKENS,
                "passage_window_codepoints": self.passage_window_codepoints,
                "passage_order": (
                    "distinct query-term IDF coverage descending, IDF density descending, "
                    "passage token count ascending, start ascending, end ascending"
                ),
            },
            "hits": [hit.to_dict() for hit in self.hits],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=True, indent=2, allow_nan=False)


def rank_corpus(
    corpus: object,
    query: object,
    *,
    limit: object = DEFAULT_LIMIT,
    span_selection: object = DEFAULT_SPAN_SELECTION,
    window_codepoints: object = DEFAULT_WINDOW_CODEPOINTS,
) -> RankedSearchResult:
    """Rank original-document spans by lexical BM25 score.

    Validates all inputs before computing. Document scores are document-level
    BM25 and are unaffected by ``span_selection`` or ``window_codepoints``. One
    representative span is returned per document:

    - ``best_passage`` (default) selects the window with the greatest distinct
      query-term IDF coverage, then the greatest IDF density per token, then the
      shortest token length, then the earliest original offsets. A window
      extends at most ``window_codepoints`` code points and ``PASSAGE_MAX_TOKENS``
      tokens from its first matched term.
    - ``earliest_token`` reproduces the earlier behaviour and reports the
      earliest matching token.

    Offsets are recorded on the raw document string first and only then
    converted, so ``ß``/``İ`` style casefold expansion can never move a span.
    Ties are broken by corpus ordinal and original offsets, so results are
    stable for identical inputs. Selection is lexical only; it never assigns
    verification status, semantic support, or factual truth.
    """
    if not isinstance(corpus, DocumentCorpus):
        raise RetrievalValidationError("corpus must be a DocumentCorpus instance.")
    tokens = _query_tokens(query)
    text_query = cast(str, query)
    selected_limit = _validate_limit(limit)
    selection = _validate_span_selection(span_selection)
    window = validate_window_codepoints(window_codepoints)

    documents = corpus.documents
    token_spans = [scan_token_spans(document.text) for document in documents]
    document_lengths = tuple(len(spans) for spans in token_spans)
    total_length = sum(document_lengths)
    if total_length == 0:
        raise RetrievalValidationError("corpus contains no lexical tokens for the query.")
    average_length = total_length / len(documents)
    document_frequency: dict[str, int] = {}
    for spans in token_spans:
        for span in {token.folded for token in spans}:
            document_frequency[span] = document_frequency.get(span, 0) + 1

    query_set = frozenset(tokens)
    inverse_frequency = idf_weights(document_frequency, len(documents), tokens)
    selection_mode: SpanSelection = selection
    candidates: list[RankedHit] = []
    for ordinal, (document, spans) in enumerate(zip(documents, token_spans, strict=True)):
        relevant_indices = [index for index, span in enumerate(spans) if span.folded in query_set]
        if not relevant_indices:
            continue
        term_frequency: dict[str, int] = {}
        for index in relevant_indices:
            token = spans[index].folded
            term_frequency[token] = term_frequency.get(token, 0) + 1
        length = document_lengths[ordinal]
        score = 0.0
        for token in tokens:
            frequency = term_frequency.get(token)
            if frequency is None:
                continue
            inverse = inverse_frequency[token]
            denominator = frequency + K1 * (1.0 - B + B * length / average_length)
            score += inverse * (frequency * (K1 + 1.0)) / denominator
        if selection_mode == "earliest_token":
            chosen = earliest_matching_token(spans, tokens)
        else:
            if len(relevant_indices) > MAX_PASSAGE_CANDIDATES:
                raise RetrievalValidationError(
                    f"document has more than {MAX_PASSAGE_CANDIDATES} query-token "
                    "occurrences; narrow the query or use span_selection='earliest_token'."
                )
            chosen = select_best_passage(spans, tokens, inverse_frequency, window_codepoints=window)
        candidates.append(
            RankedHit(
                ordinal=ordinal,
                document_id=document.document_id,
                version_id=document.version_id,
                content_hash=document.content_hash,
                start=chosen.start_cp,
                end=chosen.end_cp,
                score=score,
                span=span_units_for_document(document, chosen.start_cp, chosen.end_cp),
                span_selection=selection_mode,
                distinct_query_tokens=chosen.distinct_query_terms,
                passage_token_count=chosen.passage_token_count,
            )
        )
    candidates.sort(
        key=lambda hit: (-round(hit.score, TIE_DIGITS), hit.ordinal, hit.start, hit.end)
    )
    total_hits = len(candidates)
    selected = tuple(candidates[:selected_limit])
    return RankedSearchResult(
        snapshot_id=corpus.snapshot_id,
        query_sha256=hashlib.sha256(text_query.encode("utf-8")).hexdigest(),
        query_token_count=len(tokens),
        limit=selected_limit,
        total_hits=total_hits,
        truncated=total_hits > selected_limit,
        hits=selected,
        span_selection=selection_mode,
        passage_window_codepoints=window,
    )


def rank_metrics(
    retrieved: Sequence[int],
    relevant: Sequence[int],
    *,
    k: int,
) -> dict[str, object]:
    """Precision@k, recall@k and reciprocal rank over ordinal identifiers.

    Relevance is lexical/objective (for example, a document known to contain
    the query token), not semantic support. Undefined recall is ``None``.
    """
    if isinstance(k, bool) or not isinstance(k, int) or k <= 0:
        raise RetrievalValidationError("k must be a positive integer.")
    relevant_set = set(relevant)
    top = list(retrieved[:k])
    matches = sum(1 for item in top if item in relevant_set)
    reciprocal = 0.0
    for index, item in enumerate(retrieved, 1):
        if item in relevant_set:
            reciprocal = 1.0 / index
            break
    return {
        "k": k,
        "retrieved": len(top),
        "relevant_total": len(relevant_set),
        "relevant_in_top_k": matches,
        "precision_at_k": matches / k,
        "recall_at_k": None if not relevant_set else matches / len(relevant_set),
        "reciprocal_rank": reciprocal,
    }
