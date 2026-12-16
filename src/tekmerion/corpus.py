"""Ordered, version-aware immutable collections of original documents."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from tekmerion.documents.hashing import encode_text_utf8
from tekmerion.documents.models import Document
from tekmerion.exceptions import DocumentValidationError, RetrievalValidationError

__all__ = [
    "CORPUS_SNAPSHOT_VERSION",
    "DocumentCorpus",
    "MAX_DOCUMENTS",
    "MAX_TEXT_BYTES",
]

MAX_DOCUMENTS = 128
MAX_TEXT_BYTES = 16 * 1024 * 1024
CORPUS_SNAPSHOT_VERSION = "tekmerion.corpus-snapshot.v1"


def _require_utf8(value: str, name: str) -> None:
    try:
        encode_text_utf8(value)
    except DocumentValidationError as exc:
        raise RetrievalValidationError(
            f"{name} contains a Unicode code point that cannot be represented in UTF-8."
        ) from exc


def _canonical_snapshot_bytes(documents: tuple[Document, ...]) -> bytes:
    header = CORPUS_SNAPSHOT_VERSION.encode("utf-8")
    payload = bytearray()
    payload.extend(len(header).to_bytes(8, "big"))
    payload.extend(header)
    payload.extend(len(documents).to_bytes(8, "big"))
    for document in documents:
        for field in (document.document_id, document.version_id, document.content_hash):
            encoded = field.encode("utf-8")
            payload.extend(len(encoded).to_bytes(8, "big"))
            payload.extend(encoded)
    return bytes(payload)


@dataclass(frozen=True, init=False, repr=False)
class DocumentCorpus:
    """Immutable ordered corpus with bounded content and a snapshot ID."""

    documents: tuple[Document, ...]
    snapshot_id: str
    total_text_bytes: int

    def __init__(self, documents: Iterable[Document]) -> None:
        if isinstance(documents, (str, bytes, Mapping, set, frozenset)) or not isinstance(
            documents,
            Iterable,
        ):
            raise RetrievalValidationError(
                "corpus documents must be an ordered iterable of Document instances."
            )

        validated: list[Document] = []
        seen: dict[tuple[str, str], str] = {}
        total_text_bytes = 0
        for document in documents:
            if len(validated) >= MAX_DOCUMENTS:
                raise RetrievalValidationError(
                    f"corpus must contain at most {MAX_DOCUMENTS} documents."
                )
            if not isinstance(document, Document):
                raise RetrievalValidationError("corpus entries must be Document instances.")
            _require_utf8(document.document_id, "document_id")
            _require_utf8(document.version_id, "version_id")
            try:
                encoded_text = encode_text_utf8(document.text)
            except DocumentValidationError as exc:
                raise RetrievalValidationError(
                    "corpus document text contains a Unicode code point that "
                    "cannot be represented in UTF-8."
                ) from exc
            total_text_bytes += len(encoded_text)
            if total_text_bytes > MAX_TEXT_BYTES:
                raise RetrievalValidationError(
                    f"corpus source text exceeds the limit of {MAX_TEXT_BYTES} UTF-8 bytes."
                )
            key = (document.document_id, document.version_id)
            if key in seen:
                if seen[key] == document.content_hash:
                    raise RetrievalValidationError(
                        "corpus contains a duplicate (document_id, version_id) pair."
                    )
                raise RetrievalValidationError(
                    "corpus contains conflicting content for one (document_id, version_id) pair."
                )
            seen[key] = document.content_hash
            validated.append(document)

        copied = tuple(validated)
        snapshot_id = hashlib.sha256(_canonical_snapshot_bytes(copied)).hexdigest()
        object.__setattr__(self, "documents", copied)
        object.__setattr__(self, "snapshot_id", snapshot_id)
        object.__setattr__(self, "total_text_bytes", total_text_bytes)

    @property
    def document_count(self) -> int:
        return len(self.documents)

    def __len__(self) -> int:
        return len(self.documents)

    def __repr__(self) -> str:
        return (
            f"DocumentCorpus(snapshot_id={self.snapshot_id!r}, "
            f"document_count={self.document_count}, "
            f"total_text_bytes={self.total_text_bytes})"
        )

    def to_dict(self) -> dict[str, object]:
        """Return a safe snapshot summary without raw text or identities."""
        return {
            "snapshot_version": CORPUS_SNAPSHOT_VERSION,
            "snapshot_id": self.snapshot_id,
            "document_count": self.document_count,
            "total_text_bytes": self.total_text_bytes,
        }
