"""Tests for claims, evidence relationships, and their validation."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from tekmerion import Citation, Claim, Evidence, EvidenceRelationship
from tekmerion.evidence.relationships import coerce_relationship
from tekmerion.exceptions import ValidationError


def make_citation() -> Citation:
    return Citation(
        document_id="doc-1",
        document_hash="a" * 64,
        start=0,
        end=5,
        quote="Water",
    )


def test_claim_defaults_and_serialization() -> None:
    claim = Claim(claim_id="claim-1", text="A test claim.")
    assert claim.language is None
    assert claim.evidence_ids == ()
    assert claim.to_dict() == {
        "claim_id": "claim-1",
        "text": "A test claim.",
        "language": None,
        "evidence_ids": [],
    }


def test_claim_accepts_metadata_and_multiple_evidence_ids() -> None:
    claim = Claim(
        claim_id="claim-1",
        text="A test claim.",
        language="en",
        evidence_ids=("e-1", "e-2"),
    )
    assert claim.language == "en"
    assert claim.evidence_ids == ("e-1", "e-2")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"claim_id": "", "text": "Text."},
        {"claim_id": "claim", "text": " "},
        {"claim_id": "claim", "text": "Text.", "language": ""},
        {"claim_id": "claim", "text": "Text.", "evidence_ids": ("e", "e")},
        {"claim_id": "claim", "text": "Text.", "evidence_ids": "e-1"},
        {"claim_id": "claim", "text": "Text.", "evidence_ids": 5},
    ],
)
def test_claim_rejects_invalid_fields(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Claim(**kwargs)  # type: ignore[arg-type]


def test_claim_is_frozen() -> None:
    claim = Claim(claim_id="claim-1", text="A test claim.")
    with pytest.raises(FrozenInstanceError):
        claim.text = "Changed."  # type: ignore[misc]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (EvidenceRelationship.SUPPORTS, EvidenceRelationship.SUPPORTS),
        ("SUPPORTS", EvidenceRelationship.SUPPORTS),
        ("supports", EvidenceRelationship.SUPPORTS),
        ("  contradicts  ", EvidenceRelationship.CONTRADICTS),
        ("insufficient", EvidenceRelationship.INSUFFICIENT),
        ("not_evaluated", EvidenceRelationship.NOT_EVALUATED),
    ],
)
def test_relationship_coercion(raw: object, expected: EvidenceRelationship) -> None:
    assert coerce_relationship(raw) is expected


@pytest.mark.parametrize("raw", ["unknown", "", None, 5, []])
def test_relationship_coercion_rejects_invalid(raw: object) -> None:
    with pytest.raises(ValidationError, match="relationship must be one of"):
        coerce_relationship(raw)


def test_evidence_defaults_to_not_evaluated() -> None:
    evidence = Evidence(
        evidence_id="e-1",
        claim_id="c-1",
        citation=make_citation(),
    )
    assert evidence.relationship is EvidenceRelationship.NOT_EVALUATED
    assert evidence.relationship_source is None
    assert evidence.is_semantically_assessed is False
    assert evidence.to_dict()["relationship"] == "NOT_EVALUATED"
    assert evidence.to_dict()["citation"]["quote"] == "Water"


def test_evidence_with_assessed_relationship_requires_source() -> None:
    with pytest.raises(ValidationError, match="requires a non-empty relationship_source"):
        Evidence(
            evidence_id="e-1",
            claim_id="c-1",
            citation=make_citation(),
            relationship=EvidenceRelationship.SUPPORTS,
        )


def test_evidence_with_assessed_relationship_and_source() -> None:
    evidence = Evidence(
        evidence_id="e-1",
        claim_id="c-1",
        citation=make_citation(),
        relationship="supports",  # type: ignore[arg-type]
        relationship_source="human:annotator-1",
        note="Annotated by a human.",
    )
    assert evidence.relationship is EvidenceRelationship.SUPPORTS
    assert evidence.relationship_source == "human:annotator-1"
    assert evidence.is_semantically_assessed is True
    payload = evidence.to_dict()
    assert payload["relationship"] == "SUPPORTS"
    assert payload["note"] == "Annotated by a human."


@pytest.mark.parametrize(
    "kwargs",
    [
        {"evidence_id": "", "claim_id": "c", "citation": make_citation()},
        {"evidence_id": "e", "claim_id": "", "citation": make_citation()},
        {"evidence_id": "e", "claim_id": "c", "citation": "not-a-citation"},
        {
            "evidence_id": "e",
            "claim_id": "c",
            "citation": make_citation(),
            "relationship_source": "",
        },
        {
            "evidence_id": "e",
            "claim_id": "c",
            "citation": make_citation(),
            "note": " ",
        },
        {
            "evidence_id": "e",
            "claim_id": "c",
            "citation": make_citation(),
            "relationship": "invalid",
        },
    ],
)
def test_evidence_rejects_invalid_fields(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Evidence(**kwargs)  # type: ignore[arg-type]


def test_evidence_is_frozen() -> None:
    evidence = Evidence(
        evidence_id="e-1",
        claim_id="c-1",
        citation=make_citation(),
    )
    with pytest.raises(FrozenInstanceError):
        evidence.evidence_id = "e-2"  # type: ignore[misc]
