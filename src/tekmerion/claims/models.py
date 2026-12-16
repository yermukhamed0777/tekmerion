"""Claim records that can reference multiple evidence items."""

from __future__ import annotations

from dataclasses import dataclass

from tekmerion._validation import (
    optional_non_empty_string,
    require_non_empty_string,
    validate_string_sequence,
)


@dataclass(frozen=True)
class Claim:
    """A claim under evaluation.

    ``evidence_ids`` may be empty when the caller has not pre-linked evidence.
    When it is non-empty, the abstention evaluator requires the supplied
    evidence set to match it exactly.
    """

    claim_id: str
    text: str
    language: str | None = None
    evidence_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "claim_id", require_non_empty_string(self.claim_id, "claim_id"))
        object.__setattr__(self, "text", require_non_empty_string(self.text, "text"))
        object.__setattr__(
            self,
            "language",
            optional_non_empty_string(self.language, "language"),
        )
        object.__setattr__(
            self,
            "evidence_ids",
            validate_string_sequence(
                self.evidence_ids,
                "evidence_ids",
                require_unique=True,
            ),
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "claim_id": self.claim_id,
            "text": self.text,
            "language": self.language,
            "evidence_ids": list(self.evidence_ids),
        }
