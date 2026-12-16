"""Exact literal citation retrieval from one original document.

Retrieval proposes citation candidates only. It does not verify quotes, rank
results, normalize text, or assign semantic support.
"""

from __future__ import annotations

from collections.abc import Iterator

from tekmerion.citations.models import Citation
from tekmerion.documents.hashing import encode_text_utf8
from tekmerion.documents.models import Document
from tekmerion.exceptions import (
    DocumentValidationError,
    RetrievalValidationError,
)

__all__ = ["iter_literal_citations"]


def _require_utf8(value: str, name: str) -> None:
    try:
        encode_text_utf8(value)
    except DocumentValidationError as exc:
        raise RetrievalValidationError(
            f"{name} contains a Unicode code point that cannot be represented in UTF-8."
        ) from exc


def iter_literal_citations(
    document: Document,
    quote: str,
) -> Iterator[Citation]:
    """Yield exact literal citation candidates in ascending start order.

    The original document text is scanned directly with ``str.find``. After each
    match the search advances one code point from the previous start, so
    overlapping occurrences are retained. No chunk list or candidate collection
    is materialized.

    The supplied quote is preserved unchanged. Whitespace-only quotes are valid
    and are not trimmed. Retrieval proposes candidates only; callers must pass
    each candidate to ``verify_citation`` against the original document.

    Raises
    ------
    RetrievalValidationError
        If ``document`` is not a ``Document``, ``quote`` is not a non-empty
        string, or the document identifiers or quote are not UTF-8-encodable.
        Diagnostics do not echo identity values, source text, or quotes.
    """
    if not isinstance(document, Document):
        raise RetrievalValidationError("document must be a Document instance.")
    if not isinstance(quote, str) or quote == "":
        raise RetrievalValidationError("quote must be a non-empty string.")

    _require_utf8(document.document_id, "document_id")
    _require_utf8(document.version_id, "version_id")
    _require_utf8(quote, "quote")
    return _iter_literal_occurrences(document, quote)


def _iter_literal_occurrences(
    document: Document,
    quote: str,
) -> Iterator[Citation]:
    text = document.text
    search_from = 0
    while True:
        found = text.find(quote, search_from)
        if found < 0:
            return
        end = found + len(quote)
        yield Citation(
            document_id=document.document_id,
            document_hash=document.content_hash,
            start=found,
            end=end,
            quote=quote,
            document_version=document.version_id,
        )
        search_from = found + 1
