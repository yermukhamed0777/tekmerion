"""Evidence item connecting a claim to a citation and explicit relationship."""

from __future__ import annotations

from dataclasses import dataclass

from tekmerion._validation import optional_non_empty_string, require_non_empty_string
from tekmerion.citations.models import Citation
from tekmerion.evidence.relationships import (
    EvidenceRelationship,
    coerce_relationship,
)
from tekmerion.exceptions import EvidenceValidationError


@dataclass(frozen=True)
class Evidence:
    """One citation and its explicitly supplied relationship to a claim.

    The default relationship is ``NOT_EVALUATED``. To set any other value, the
    caller must also provide a non-empty ``relationship_source`` (for example a
    human annotation identifier, a documented procedure, or a future optional
    semantic adapter identifier). Tekmerion does not verify that semantic
    relationship or turn it into a truth judgment.
    """

    evidence_id: str
    claim_id: str
    citation: Citation
    relationship: EvidenceRelationship = EvidenceRelationship.NOT_EVALUATED
    relationship_source: str | None = None
    note: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "evidence_id",
            require_non_empty_string(self.evidence_id, "evidence_id"),
        )
        object.__setattr__(
            self,
            "claim_id",
            require_non_empty_string(self.claim_id, "claim_id"),
        )
        if not isinstance(self.citation, Citation):
            raise EvidenceValidationError("citation must be a Citation instance.")
        relationship = coerce_relationship(self.relationship)
        object.__setattr__(self, "relationship", relationship)
        object.__setattr__(
            self,
            "relationship_source",
            optional_non_empty_string(self.relationship_source, "relationship_source"),
        )
        object.__setattr__(self, "note", optional_non_empty_string(self.note, "note"))
        if (
            relationship is not EvidenceRelationship.NOT_EVALUATED
            and self.relationship_source is None
        ):
            raise EvidenceValidationError(
                "A non-NOT_EVALUATED evidence relationship requires a non-empty "
                "relationship_source recording who or what supplied it."
            )

    @property
    def is_semantically_assessed(self) -> bool:
        """Whether a relationship other than NOT_EVALUATED was supplied."""
        return self.relationship is not EvidenceRelationship.NOT_EVALUATED

    def to_dict(self) -> dict[str, object]:
        return {
            "evidence_id": self.evidence_id,
            "claim_id": self.claim_id,
            "citation": self.citation.to_dict(),
            "relationship": self.relationship.value,
            "relationship_source": self.relationship_source,
            "note": self.note,
        }
