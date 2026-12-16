"""Regression checks for the executable examples in the README."""

from __future__ import annotations

from tekmerion import (
    AbstentionAction,
    AbstentionEvaluator,
    AbstentionPolicy,
    Citation,
    CitationVerifier,
    Claim,
    Document,
    Evidence,
    EvidenceRelationship,
    VerificationStatus,
)


def test_readme_quick_start_offsets_are_correct() -> None:
    document = Document(
        document_id="example-001",
        text="Water freezes at 0°C under standard conditions.",
    )
    quote = "Water freezes at 0°"
    assert len(quote) == 19
    citation = Citation(
        document_id=document.document_id,
        document_hash=document.content_hash,
        start=0,
        end=19,
        quote=quote,
    )
    result = CitationVerifier().verify(document=document, citation=citation)
    assert result.status is VerificationStatus.EXACT_MATCH
    assert document.text[0:19] == quote


def test_readme_abstention_example_withholds_unassessed_evidence() -> None:
    document = Document(
        document_id="example-001",
        text="Water freezes at 0°C under standard conditions.",
    )
    citation = Citation(
        document_id=document.document_id,
        document_hash=document.content_hash,
        start=0,
        end=19,
        quote="Water freezes at 0°",
    )
    claim = Claim(
        claim_id="claim-001",
        text="Water freezes at zero degrees Celsius under standard conditions.",
    )
    evidence = Evidence(
        evidence_id="evidence-001",
        claim_id=claim.claim_id,
        citation=citation,
        relationship=EvidenceRelationship.NOT_EVALUATED,
    )
    decision = AbstentionEvaluator().evaluate(
        claim=claim,
        evidence=[evidence],
        documents={document.document_id: document},
        policy=AbstentionPolicy(require_semantic_assessment=True),
    )
    assert decision.action is AbstentionAction.ABSTAIN
    assert [reason.code for reason in decision.reasons] == [
        "semantic_assessment_missing",
        "insufficient_support",
    ]
