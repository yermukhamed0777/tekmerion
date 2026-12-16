"""Evidence records and explicit relationship labels."""

from tekmerion.evidence.models import Evidence
from tekmerion.evidence.relationships import EvidenceRelationship, coerce_relationship

__all__ = ["Evidence", "EvidenceRelationship", "coerce_relationship"]
