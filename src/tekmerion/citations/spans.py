"""Unicode-safe source-span conventions and checks."""

from __future__ import annotations

OFFSET_CONVENTION = "zero-based Unicode code-point offsets with an exclusive end boundary"

SPAN_ISSUE_MESSAGES: dict[str, str] = {
    "offsets_not_integers": "start and end offsets must both be integers.",
    "negative_start": "start offset must be non-negative.",
    "negative_end": "end offset must be non-negative.",
    "reversed_span": "end offset must not be smaller than start offset.",
    "out_of_range": "the span extends beyond the end of the source text.",
    "zero_length_span": "the span must reference at least one character.",
}


def span_issue(start: object, end: object, text_length: int) -> str | None:
    """Return a stable issue code for an invalid span, or None when valid.

    Python string indexing is by Unicode code point. A combining character is
    its own code point and must be counted separately. The end boundary is
    exclusive, so a valid non-empty span satisfies
    ``0 <= start < end <= len(text)``.
    """
    if (
        isinstance(start, bool)
        or isinstance(end, bool)
        or not isinstance(start, int)
        or not isinstance(end, int)
    ):
        return "offsets_not_integers"
    if start < 0:
        return "negative_start"
    if end < 0:
        return "negative_end"
    if end < start:
        return "reversed_span"
    if start > text_length or end > text_length:
        return "out_of_range"
    if start == end:
        return "zero_length_span"
    return None


def source_text_at(text: str, start: int, end: int) -> str:
    """Return the exact source slice or raise ``ValueError`` for an invalid span."""
    if not isinstance(text, str):
        raise ValueError("text must be a string.")
    problem = span_issue(start, end, len(text))
    if problem is not None:
        raise ValueError(SPAN_ISSUE_MESSAGES[problem])
    return text[start:end]
