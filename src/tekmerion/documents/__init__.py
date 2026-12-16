"""Document models, hashing, diagnostics, and reversible chunks."""

from tekmerion.documents.chunks import DocumentChunk, chunk_document, map_chunk_span
from tekmerion.documents.hashing import (
    HASH_ALGORITHM,
    HASH_ENCODING_CONVENTION,
    encode_text_utf8,
    hash_text,
    is_sha256_hex,
)
from tekmerion.documents.models import Document
from tekmerion.documents.normalization import (
    NormalizationInfo,
    is_nfc,
    is_nfd,
    normalization_info,
)

__all__ = [
    "Document",
    "DocumentChunk",
    "HASH_ALGORITHM",
    "HASH_ENCODING_CONVENTION",
    "NormalizationInfo",
    "chunk_document",
    "encode_text_utf8",
    "hash_text",
    "is_nfc",
    "is_nfd",
    "is_sha256_hex",
    "map_chunk_span",
    "normalization_info",
]
