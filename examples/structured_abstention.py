"""Show how an exact citation can still lead to a structured abstention."""

from __future__ import annotations

from tekmerion import (
    AbstentionEvaluator,
    AbstentionPolicy,
    Citation,
    Claim,
    Document,
    Evidence,
    EvidenceRelationship,
)


def main() -> None:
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
    documents = {document.document_id: document}
    evaluator = AbstentionEvaluator()

    strict = evaluator.evaluate(
        claim,
        [evidence],
        documents,
        AbstentionPolicy(require_semantic_assessment=True),
    )
    print("Policy requiring semantic assessment:")
    print(f"  action={strict.action.value}")
    print(f"  reasons={[reason.code for reason in strict.reasons]}")
    print(f"  supporting={strict.supporting_evidence_count}")
    print(f"  explanation={strict.explanation}")

    citation_only = evaluator.evaluate(
        claim,
        [evidence],
        documents,
        AbstentionPolicy(require_semantic_assessment=False),
    )
    print("Policy checking citation integrity only:")
    print(f"  action={citation_only.action.value}")
    print(f"  explanation={citation_only.explanation}")

    # A relationship label must come from a human, a documented procedure, or a
    # future optional adapter. Here the annotation is synthetic and explicitly
    # labeled as such; the library does not verify that it is correct.
    annotated = Evidence(
        evidence_id="evidence-002",
        claim_id=claim.claim_id,
        citation=citation,
        relationship=EvidenceRelationship.SUPPORTS,
        relationship_source="synthetic-example-annotation",
    )
    annotated_decision = evaluator.evaluate(
        claim,
        [annotated],
        documents,
        AbstentionPolicy(require_semantic_assessment=True),
    )
    print("With an explicitly supplied synthetic relationship:")
    print(f"  action={annotated_decision.action.value}")
    print("  This is not a semantic engine output or a truth proof.")


if __name__ == "__main__":
    main()
