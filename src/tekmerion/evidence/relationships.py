"""Explicit evidence-to-claim relationship labels."""

from __future__ import annotations

from enum import Enum

from tekmerion.exceptions import ValidationError


class EvidenceRelationship(str, Enum):
    """Relationship supplied by a human or a separately documented procedure.

    The deterministic citation verifier never assigns these values.
    """

    SUPPORTS = "SUPPORTS"
    CONTRADICTS = "CONTRADICTS"
    INSUFFICIENT = "INSUFFICIENT"
    NOT_EVALUATED = "NOT_EVALUATED"


def coerce_relationship(value: object) -> EvidenceRelationship:
    """Parse an enum value or its case-insensitive string name."""
    if isinstance(value, EvidenceRelationship):
        return value
    if isinstance(value, str):
        try:
            return EvidenceRelationship(value.strip().upper())
        except ValueError:
            pass
    allowed = ", ".join(item.value for item in EvidenceRelationship)
    raise ValidationError(f"relationship must be one of: {allowed}.")
