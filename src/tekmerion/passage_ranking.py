"""Unicode-exact, code-point-bounded passage localisation for lexical ranking.

Tokens are scanned over the untouched document string, so every recorded
``[start_cp, end_cp)`` pair is a Python code-point index into the raw text.
Only the individual token slice is casefolded, and only for matching: the
folded form is never used to derive or repair an offset. Length-changing
casefold mappings (``"ß".casefold() == "ss"``, ``"İ".casefold() == "i\\u0307"``)
would corrupt every downstream span if folded offsets were mapped back onto
raw text.

Selection is a two-pointer sweep over the matched query-term occurrences. Both
pointers advance monotonically, so the sweep is O(M * T) for M occurrences of
T distinct query terms: no substring scan, no nested candidate rescan, and no
regex backtracking. Windows are bounded in code points *and* tokens, so the
work per document stays proportional to the document length.

This module selects representative evidence spans only. It never assigns
verification status, semantic support, or factual truth.
"""

from __future__ import annotations

import math
import re
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import cast

from tekmerion.documents.models import Document
from tekmerion.exceptions import RetrievalValidationError
from tekmerion.span_units import convert_offset_span

__all__ = [
    "DEFAULT_WINDOW_CODEPOINTS",
    "MAX_PASSAGE_CANDIDATES",
    "MAX_WINDOW_CODEPOINTS",
    "MIN_WINDOW_CODEPOINTS",
    "PASSAGE_MAX_TOKENS",
    "TIE_DIGITS",
    "TOKEN_RE",
    "PassageSelection",
    "TokenSpan",
    "earliest_matching_token",
    "idf_weights",
    "scan_token_spans",
    "select_best_passage",
    "span_units_for_document",
    "validate_window_codepoints",
]

PASSAGE_MAX_TOKENS = 32
MAX_PASSAGE_CANDIDATES = 4096
DEFAULT_WINDOW_CODEPOINTS = 240
MIN_WINDOW_CODEPOINTS = 8
MAX_WINDOW_CODEPOINTS = 65536
TIE_DIGITS = 12
TOKEN_RE = re.compile(r"\w+", re.UNICODE)


@dataclass(frozen=True)
class TokenSpan:
    """One token scanned from the raw document string.

    ``raw`` is the exact untouched slice ``text[start_cp:end_cp]`` and
    ``folded`` is the match key derived from that slice alone.
    """

    raw: str
    folded: str
    start_cp: int
    end_cp: int


@dataclass(frozen=True)
class PassageSelection:
    """A representative evidence span expressed in raw code-point offsets."""

    start_cp: int
    end_cp: int
    distinct_query_terms: int
    passage_token_count: int
    idf_coverage: float

    def to_dict(self) -> dict[str, object]:
        return {
            "codepoint": [self.start_cp, self.end_cp],
            "distinct_query_terms": self.distinct_query_terms,
            "passage_token_count": self.passage_token_count,
            "idf_coverage": round(self.idf_coverage, TIE_DIGITS),
        }


def scan_token_spans(text: str) -> list[TokenSpan]:
    """Scan ``text`` once, keeping raw code-point offsets for every token."""
    if not isinstance(text, str):
        raise RetrievalValidationError("text must be a string.")
    spans: list[TokenSpan] = []
    for match in TOKEN_RE.finditer(text):
        raw = match.group(0)
        folded = raw.casefold()
        if folded:
            spans.append(
                TokenSpan(raw=raw, folded=folded, start_cp=match.start(), end_cp=match.end())
            )
    return spans


def validate_window_codepoints(value: object) -> int:
    """Return a validated passage window bound in code points."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise RetrievalValidationError("window_codepoints must be an integer.")
    if not MIN_WINDOW_CODEPOINTS <= value <= MAX_WINDOW_CODEPOINTS:
        raise RetrievalValidationError(
            f"window_codepoints must be between {MIN_WINDOW_CODEPOINTS} "
            f"and {MAX_WINDOW_CODEPOINTS}."
        )
    return value


def idf_weights(
    document_frequency: Mapping[str, int],
    document_count: int,
    query_terms: Sequence[str],
) -> dict[str, float]:
    """BM25 inverse document frequency for each distinct query term."""
    weights: dict[str, float] = {}
    for term in query_terms:
        frequency = document_frequency.get(term, 0)
        weights[term] = math.log(1.0 + (document_count - frequency + 0.5) / (frequency + 0.5))
    return weights


def _select(
    start_cp: int,
    end_cp: int,
    distinct: int,
    token_count: int,
    coverage: float,
) -> PassageSelection:
    return PassageSelection(
        start_cp=start_cp,
        end_cp=end_cp,
        distinct_query_terms=distinct,
        passage_token_count=token_count,
        idf_coverage=coverage,
    )


def earliest_matching_token(
    tokens: Sequence[TokenSpan],
    query_terms: Sequence[str],
) -> PassageSelection:
    """Return the first occurrence of any query term (previous behaviour)."""
    query_set = frozenset(query_terms)
    for token in tokens:
        if token.folded in query_set:
            return _select(token.start_cp, token.end_cp, 1, 1, 0.0)
    raise RetrievalValidationError("document has no query-term occurrence to localise.")


def select_best_passage(
    tokens: Sequence[TokenSpan],
    query_terms: Sequence[str],
    idf: Mapping[str, float],
    *,
    window_codepoints: int = DEFAULT_WINDOW_CODEPOINTS,
) -> PassageSelection:
    """Select the densest high-IDF evidence window in one document.

    Candidate windows are ranked by total IDF of the distinct query terms they
    contain (descending), then by IDF density per passage token (descending),
    then by passage token count (ascending), then by original code-point
    offsets (ascending). Every window starts on a matched query term and is
    trimmed to the last term needed for its coverage.
    """
    window = validate_window_codepoints(window_codepoints)
    query_set = frozenset(query_terms)
    matched = [index for index, token in enumerate(tokens) if token.folded in query_set]
    if not matched:
        raise RetrievalValidationError("document has no query-term occurrence to localise.")
    if len(matched) > MAX_PASSAGE_CANDIDATES:
        raise RetrievalValidationError(
            f"document has more than {MAX_PASSAGE_CANDIDATES} query-token occurrences; "
            "narrow the query or use span_selection='earliest_token'."
        )

    # Apply the occurrence ceiling before removing matches too wide to anchor a window.
    matched = [i for i in matched if tokens[i].end_cp - tokens[i].start_cp <= window]
    if not matched:
        raise RetrievalValidationError(
            "no complete matching token fits window_codepoints; increase the window "
            "or use span_selection='earliest_token'."
        )

    active: dict[str, deque[int]] = {}
    right = 0
    best: PassageSelection | None = None
    best_key: tuple[float, float, int, int, int] | None = None

    for start_index in matched:
        start_cp = tokens[start_index].start_cp
        # Both pointers only move forward, so this sweep is linear in ``matched``.
        while right < len(matched):
            covered_index = matched[right]
            covered = tokens[covered_index]
            if covered.end_cp - start_cp > window:
                break
            if covered_index - start_index + 1 > PASSAGE_MAX_TOKENS:
                break
            queue = active.get(covered.folded)
            if queue is None:
                queue = deque()
                active[covered.folded] = queue
            queue.append(covered_index)
            right += 1

        coverage = 0.0
        distinct = 0
        end_index = start_index
        for term, queue in active.items():
            if not queue:
                continue
            distinct += 1
            coverage += idf.get(term, 0.0)
            if queue[0] > end_index:
                end_index = queue[0]
        end_cp = tokens[end_index].end_cp
        token_count = end_index - start_index + 1
        density = coverage / token_count
        key = (
            -round(coverage, TIE_DIGITS),
            -round(density, TIE_DIGITS),
            token_count,
            start_cp,
            end_cp,
        )
        if best_key is None or key < best_key:
            best_key = key
            best = _select(start_cp, end_cp, distinct, token_count, coverage)

        # Drop this window's first occurrence so the next window starts later.
        popped = active[tokens[start_index].folded]
        popped.popleft()
        if not popped:
            del active[tokens[start_index].folded]

    if best is None:
        raise RetrievalValidationError("no candidate passage window could be selected.")
    return best


def span_units_for_document(
    document: Document,
    start_cp: int,
    end_cp: int,
) -> dict[str, list[int]]:
    """Convert a raw code-point span into all three supported offset units."""
    if not isinstance(document, Document):
        raise RetrievalValidationError("document must be a Document instance.")
    converted = convert_offset_span(document, unit="codepoint", start=start_cp, end=end_cp)
    return cast(
        dict[str, list[int]],
        {
            "codepoint": [converted.codepoint.start, converted.codepoint.end],
            "utf8-byte": [converted.utf8_byte.start, converted.utf8_byte.end],
            "utf16-unit": [converted.utf16_unit.start, converted.utf16_unit.end],
        },
    )
