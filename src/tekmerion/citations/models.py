"""Citation record and source-span fields."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Citation:
    """A citation request identifying a source version and quoted span.

    This is an untrusted-input record: its fields are not validated at
    construction time. ``CitationVerifier`` performs the deterministic checks
    and returns structured statuses. A citation quote is evidence of text at a
    span, not evidence that a claim is true.
    """

    document_id: str
    document_hash: str
    start: int
    end: int
    quote: str
    citation_id: str | None = None
    document_version: str | None = None

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-ready citation payload for a well-formed citation."""
        payload: dict[str, object] = {
            "document_id": self.document_id,
            "document_hash": self.document_hash,
            "start": self.start,
            "end": self.end,
            "quote": self.quote,
        }
        if self.citation_id is not None:
            payload["citation_id"] = self.citation_id
        if self.document_version is not None:
            payload["document_version"] = self.document_version
        return payload
