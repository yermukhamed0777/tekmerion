"""Deterministic, reversible document chunks and citation mapping.

These records are deliberately narrow: they preserve a window of the original
document and map a local span back to absolute code-point offsets. They do not
perform retrieval, normalization, semantic assessment, or text searching.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

from tekmerion._validation import require_non_empty_string
from tekmerion.citations.models import Citation
from tekmerion.citations.spans import SPAN_ISSUE_MESSAGES, span_issue
from tekmerion.documents.hashing import encode_text_utf8, is_sha256_hex
from tekmerion.documents.models import Document
from tekmerion.exceptions import (
    ChunkValidationError,
    DocumentValidationError,
    ValidationError,
)

__all__ = ["DocumentChunk", "chunk_document", "map_chunk_span"]


def _chunk_identity(
    document_id: str,
    version_id: str,
    content_hash: str,
    start: int,
    end: int,
) -> str:
    """Derive a stable chunk ID from canonical document and span metadata."""
    canonical = json.dumps(
        {
            "content_hash": content_hash,
            "document_id": document_id,
            "end": end,
            "start": start,
            "version_id": version_id,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return f"chunk-{digest}"


def _chunk_string(value: object, name: str) -> str:
    try:
        validated = require_non_empty_string(value, name)
    except ValidationError as exc:
        raise ChunkValidationError(str(exc)) from exc
    try:
        encode_text_utf8(validated)
    except DocumentValidationError as exc:
        raise ChunkValidationError(
            f"{name} contains a Unicode code point that cannot be represented "
            "in UTF-8 (for example, a lone surrogate)."
        ) from exc
    return validated


@dataclass(frozen=True)
class DocumentChunk:
    """An immutable original-text window with a stable identity.

    The full document content hash and version label tie the chunk to one
    original document version. ``text`` is exactly the original slice
    ``document.text[start:end]``; chunk construction checks its length and
    metadata, including UTF-8-encodable document and version identity strings,
    while :func:`map_chunk_span` checks the slice against the supplied original
    document before mapping a local quotation span.
    """

    document_id: str
    version_id: str
    content_hash: str
    start: int
    end: int
    text: str
    chunk_id: str = field(init=False)

    def __post_init__(self) -> None:
        document_id = _chunk_string(self.document_id, "document_id")
        version_id = _chunk_string(self.version_id, "version_id")
        content_hash = self.content_hash
        if not isinstance(content_hash, str) or not is_sha256_hex(content_hash):
            raise ChunkValidationError(
                "content_hash must be a 64-character hexadecimal SHA-256 value."
            )
        content_hash = content_hash.lower()

        if isinstance(self.start, bool) or not isinstance(self.start, int):
            raise ChunkValidationError("chunk start must be an integer.")
        if isinstance(self.end, bool) or not isinstance(self.end, int):
            raise ChunkValidationError("chunk end must be an integer.")
        if self.start < 0:
            raise ChunkValidationError("chunk start must be non-negative.")
        if self.end <= self.start:
            raise ChunkValidationError("chunk end must be greater than chunk start.")
        if not isinstance(self.text, str):
            raise ChunkValidationError("chunk text must be a string.")
        if not self.text:
            raise ChunkValidationError("chunk text must not be empty.")
        if len(self.text) != self.end - self.start:
            raise ChunkValidationError("chunk text length must equal end minus start.")
        try:
            encode_text_utf8(self.text)
        except DocumentValidationError as exc:
            raise ChunkValidationError(
                "chunk text contains a code point that cannot be encoded as UTF-8."
            ) from exc

        object.__setattr__(self, "document_id", document_id)
        object.__setattr__(self, "version_id", version_id)
        object.__setattr__(self, "content_hash", content_hash)
        object.__setattr__(
            self,
            "chunk_id",
            _chunk_identity(
                document_id,
                version_id,
                content_hash,
                self.start,
                self.end,
            ),
        )


def _validate_window(size: object, overlap: object) -> tuple[int, int]:
    if isinstance(size, bool) or not isinstance(size, int):
        raise ChunkValidationError("size must be an integer greater than zero.")
    if size <= 0:
        raise ChunkValidationError("size must be greater than zero.")
    if isinstance(overlap, bool) or not isinstance(overlap, int):
        raise ChunkValidationError("overlap must be an integer.")
    if overlap < 0 or overlap >= size:
        raise ChunkValidationError("overlap must satisfy 0 <= overlap < size.")
    return size, overlap


def chunk_document(
    document: Document,
    size: int,
    overlap: int = 0,
) -> tuple[DocumentChunk, ...]:
    """Split a document into deterministic fixed-size overlapping windows.

    ``size`` is the window length in Unicode code points and must be a positive
    integer. ``overlap`` is the number of code points shared by adjacent
    windows and must be an integer with ``0 <= overlap < size``. Boolean values
    are rejected.

    The advance is ``size - overlap``. Chunks contain the exact original slices,
    are never empty, and the windowing stops once the end of the document is
    reached. Empty documents yield no chunks. The document itself is immutable;
    the returned records contain only the relevant slice and metadata.
    """
    if not isinstance(document, Document):
        raise TypeError("document must be a Document instance.")
    size_value, overlap_value = _validate_window(size, overlap)

    text = document.text
    if not text:
        return ()

    advance = size_value - overlap_value
    chunks: list[DocumentChunk] = []
    start = 0
    text_length = len(text)
    while start < text_length:
        end = min(start + size_value, text_length)
        chunks.append(
            DocumentChunk(
                document_id=document.document_id,
                version_id=document.version_id,
                content_hash=document.content_hash,
                start=start,
                end=end,
                text=text[start:end],
            )
        )
        if end == text_length:
            break
        start += advance
    return tuple(chunks)


def _validate_chunk_against_document(
    document: Document,
    chunk: DocumentChunk,
) -> None:
    if not isinstance(chunk, DocumentChunk):
        raise TypeError("chunk must be a DocumentChunk instance.")
    if chunk.document_id != document.document_id:
        raise ChunkValidationError("chunk document_id does not match the supplied document.")
    if chunk.version_id != document.version_id:
        raise ChunkValidationError("chunk version_id does not match the supplied document version.")
    if chunk.content_hash != document.content_hash:
        raise ChunkValidationError(
            "chunk content_hash does not match the supplied document content."
        )
    if chunk.start < 0 or chunk.end > len(document.text) or chunk.end <= chunk.start:
        raise ChunkValidationError("chunk bounds do not fit within the supplied original document.")
    if document.text[chunk.start : chunk.end] != chunk.text:
        raise ChunkValidationError(
            "chunk text does not equal the original document slice; the chunk "
            "record is stale or altered."
        )
    if chunk.chunk_id != _chunk_identity(
        chunk.document_id,
        chunk.version_id,
        chunk.content_hash,
        chunk.start,
        chunk.end,
    ):
        raise ChunkValidationError(
            "chunk identity does not match its document metadata and offsets."
        )


def map_chunk_span(
    document: Document,
    chunk: DocumentChunk,
    *,
    local_start: int,
    local_end: int,
    quote: str,
    citation_id: str | None = None,
) -> Citation:
    """Map a validated chunk-local span to an absolute original citation.

    The chunk is first checked for the correct document ID, version, full
    content hash, absolute bounds, and exact original slice. The local span is
    then checked as a nonempty code-point span within that chunk before the
    chunk start is added. A stale or altered chunk raises
    :class:`ChunkValidationError`.

    The quote is carried through unchanged. This function does **not** compare
    it with either the chunk or the original source; that is the deterministic
    verifier's task. In particular, a changed quote must remain changed and
    fail later verification rather than being replaced with source text.
    """
    if not isinstance(document, Document):
        raise TypeError("document must be a Document instance.")
    _validate_chunk_against_document(document, chunk)
    if not isinstance(quote, str):
        raise ChunkValidationError("quote must be a string.")

    issue = span_issue(local_start, local_end, len(chunk.text))
    if issue is not None:
        raise ChunkValidationError(f"chunk-local span is invalid: {SPAN_ISSUE_MESSAGES[issue]}")

    absolute_start = chunk.start + local_start
    absolute_end = chunk.start + local_end
    return Citation(
        citation_id=citation_id,
        document_id=document.document_id,
        document_hash=document.content_hash,
        document_version=document.version_id,
        start=absolute_start,
        end=absolute_end,
        quote=quote,
    )
