"""Immutable document representation and content identity."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from tekmerion._validation import optional_non_empty_string, require_non_empty_string
from tekmerion.documents.hashing import hash_text, is_sha256_hex
from tekmerion.exceptions import DocumentValidationError

_ALLOWED_FIELDS = frozenset(
    {
        "document_id",
        "text",
        "title",
        "language",
        "source_id",
        "source_url",
        "version_id",
        "created_at",
        "retrieved_at",
        "content_hash",
    }
)
_REQUIRED_FIELDS = ("document_id", "text")


@dataclass(frozen=True)
class Document:
    """An immutable document with a deterministic content hash.

    The hash is SHA-256 over the original text encoded as UTF-8. Source
    metadata is descriptive only and is never fetched. The hash establishes
    content integrity, not source authenticity or factual accuracy.
    """

    document_id: str
    text: str
    title: str | None = None
    language: str | None = None
    source_id: str | None = None
    source_url: str | None = None
    version_id: str = "1"
    created_at: str | None = None
    retrieved_at: str | None = None
    content_hash: str = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "document_id",
            require_non_empty_string(self.document_id, "document_id"),
        )
        if not isinstance(self.text, str):
            raise DocumentValidationError("text must be a string.")
        for name in ("title", "language", "source_id", "source_url", "created_at", "retrieved_at"):
            object.__setattr__(
                self,
                name,
                optional_non_empty_string(getattr(self, name), name),
            )
        object.__setattr__(
            self,
            "version_id",
            require_non_empty_string(self.version_id, "version_id"),
        )
        object.__setattr__(self, "content_hash", hash_text(self.text))

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-ready document payload without a top-level envelope."""
        return {
            "document_id": self.document_id,
            "text": self.text,
            "title": self.title,
            "language": self.language,
            "source_id": self.source_id,
            "source_url": self.source_url,
            "version_id": self.version_id,
            "created_at": self.created_at,
            "retrieved_at": self.retrieved_at,
            "content_hash": self.content_hash,
        }

    @classmethod
    def from_dict(cls, payload: object) -> Document:
        """Parse and validate a document payload.

        If a ``content_hash`` field is present, it must equal the hash computed
        from ``text``. A mismatch is rejected instead of silently recomputed.
        """
        if not isinstance(payload, Mapping):
            raise DocumentValidationError("document payload must be an object.")
        keys = set(payload)
        missing = [name for name in _REQUIRED_FIELDS if name not in payload]
        if missing:
            raise DocumentValidationError(
                f"document payload is missing required field(s): {', '.join(missing)}."
            )
        unknown = sorted(str(key) for key in keys - _ALLOWED_FIELDS)
        if unknown:
            raise DocumentValidationError(
                f"document payload has unknown field(s): {', '.join(unknown)}."
            )
        document = cls(
            document_id=payload["document_id"],
            text=payload["text"],
            title=payload.get("title"),
            language=payload.get("language"),
            source_id=payload.get("source_id"),
            source_url=payload.get("source_url"),
            version_id=payload.get("version_id", "1"),
            created_at=payload.get("created_at"),
            retrieved_at=payload.get("retrieved_at"),
        )
        if "content_hash" in payload:
            provided = payload["content_hash"]
            if not is_sha256_hex(provided):
                raise DocumentValidationError(
                    "document content_hash must be a 64-character hexadecimal SHA-256 value."
                )
            if provided.lower() != document.content_hash:
                raise DocumentValidationError(
                    "document content_hash does not match the hash computed from text; "
                    "the record may have been modified."
                )
        return document
