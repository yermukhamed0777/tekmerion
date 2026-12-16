"""Tests for structured abstention policies and decisions."""

from __future__ import annotations

import pytest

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
    evaluate_abstention,
)
from tekmerion.exceptions import (
    AbstentionPolicyError,
    EvidenceValidationError,
)


def setup(
    *,
    quote: str = "Water",
    relationship: EvidenceRelationship | str = EvidenceRelationship.NOT_EVALUATED,
    relationship_source: str | None = None,
    claim_evidence_ids: tuple[str, ...] = (),
    start: int = 0,
    end: int = 5,
    citation_hash: str | None = None,
) -> tuple[Document, Citation, Claim, Evidence, dict[str, Document]]:
    document = Document(
        document_id="doc-1",
        text="Water freezes at 0°C.",
        version_id="2",
    )
    citation = Citation(
        document_id=document.document_id,
        document_hash=document.content_hash if citation_hash is None else citation_hash,
        start=start,
        end=end,
        quote=quote,
    )
    claim = Claim(
        claim_id="claim-1",
        text="Water freezes at zero degrees Celsius.",
        evidence_ids=claim_evidence_ids,
    )
    evidence = Evidence(
        evidence_id="e-1",
        claim_id=claim.claim_id,
        citation=citation,
        relationship=relationship,
        relationship_source=relationship_source,
    )
    return document, citation, claim, evidence, {document.document_id: document}


def test_exact_match_responds_under_default_policy() -> None:
    _, _, claim, evidence, documents = setup()
    decision = AbstentionEvaluator().evaluate(claim, [evidence], documents)
    assert decision.action is AbstentionAction.RESPOND
    assert decision.should_respond is True
    assert decision.reasons == ()
    assert decision.supporting_evidence_count == 0
    assert decision.contradicting_evidence_count == 0
    assert decision.not_evaluated_count == 1
    assert len(decision.verifications) == 1
    assert decision.verifications[0].result.status is VerificationStatus.EXACT_MATCH
    assert "not the factual truth" in decision.explanation


def test_no_citations_abstains_when_required() -> None:
    _, _, claim, _, documents = setup()
    decision = AbstentionEvaluator().evaluate(claim, [], documents)
    assert decision.action is AbstentionAction.ABSTAIN
    assert [reason.code for reason in decision.reasons] == ["no_citations"]
    assert decision.verifications == ()
    assert "not proof" in decision.explanation


def test_no_citations_can_be_allowed_by_policy() -> None:
    _, _, claim, _, documents = setup()
    policy = AbstentionPolicy(require_citations=False, require_semantic_assessment=False)
    decision = AbstentionEvaluator().evaluate(claim, [], documents, policy)
    assert decision.action is AbstentionAction.RESPOND


def test_missing_document_abstains_by_default() -> None:
    _, _, claim, evidence, _ = setup()
    decision = AbstentionEvaluator().evaluate(claim, [evidence], {})
    assert decision.action is AbstentionAction.ABSTAIN
    assert [reason.code for reason in decision.reasons] == ["document_not_found"]
    assert decision.verifications[0].result.status is VerificationStatus.DOCUMENT_NOT_FOUND


def test_document_id_mismatch_is_document_not_found() -> None:
    _, _, claim, evidence, documents = setup()
    wrong_document = Document(document_id="other", text="Other.")
    decision = AbstentionEvaluator().evaluate(
        claim,
        [evidence],
        {"other": wrong_document},
    )
    assert decision.action is AbstentionAction.ABSTAIN
    assert "document_not_found" in [reason.code for reason in decision.reasons]


def test_version_mismatch_abstains_by_default() -> None:
    _, _, claim, evidence, documents = setup(citation_hash="b" * 64)
    decision = AbstentionEvaluator().evaluate(claim, [evidence], documents)
    assert decision.action is AbstentionAction.ABSTAIN
    codes = [reason.code for reason in decision.reasons]
    assert codes == ["version_mismatch"]
    assert decision.verifications[0].result.status is VerificationStatus.VERSION_MISMATCH


def test_quote_mismatch_abstains_under_exact_policy() -> None:
    _, _, claim, evidence, documents = setup(quote="water")
    decision = AbstentionEvaluator().evaluate(claim, [evidence], documents)
    assert decision.action is AbstentionAction.ABSTAIN
    codes = [reason.code for reason in decision.reasons]
    assert codes == ["citation_not_exact"]
    assert decision.reasons[0].verification_status is VerificationStatus.QUOTE_MISMATCH


def test_invalid_span_abstains_under_exact_policy() -> None:
    _, _, claim, evidence, documents = setup(end=1000)
    decision = AbstentionEvaluator().evaluate(claim, [evidence], documents)
    assert decision.action is AbstentionAction.ABSTAIN
    assert decision.reasons[0].verification_status is VerificationStatus.INVALID_SPAN


def test_malformed_citation_abstains_even_if_other_checks_are_disabled() -> None:
    document, _, claim, evidence, documents = setup()
    evidence = Evidence(
        evidence_id="e-bad",
        claim_id=claim.claim_id,
        citation=Citation(
            document_id=document.document_id,
            document_hash="not-a-hash",
            start=0,
            end=5,
            quote="Water",
        ),
    )
    policy = AbstentionPolicy(
        require_document_found=False,
        require_version_match=False,
        require_exact_citations=False,
    )
    decision = AbstentionEvaluator().evaluate(claim, [evidence], documents, policy)
    assert decision.action is AbstentionAction.ABSTAIN
    codes = [reason.code for reason in decision.reasons]
    assert codes == ["malformed_citation"]


def test_policy_can_allow_a_non_exact_citation() -> None:
    _, _, claim, evidence, documents = setup(quote="water")
    policy = AbstentionPolicy(
        require_document_found=False,
        require_version_match=False,
        require_exact_citations=False,
    )
    decision = AbstentionEvaluator().evaluate(claim, [evidence], documents, policy)
    assert decision.action is AbstentionAction.RESPOND
    assert decision.verifications[0].result.status is VerificationStatus.QUOTE_MISMATCH


def test_require_document_can_be_disabled_but_exactness_still_fails() -> None:
    _, _, claim, evidence, _ = setup()
    policy = AbstentionPolicy(require_document_found=False)
    decision = AbstentionEvaluator().evaluate(claim, [evidence], {}, policy)
    assert decision.action is AbstentionAction.ABSTAIN
    codes = [reason.code for reason in decision.reasons]
    assert codes == ["citation_not_exact"]
    assert decision.verifications[0].result.status is VerificationStatus.DOCUMENT_NOT_FOUND


def test_require_version_can_be_disabled_but_exactness_still_fails() -> None:
    _, _, claim, evidence, documents = setup(citation_hash="b" * 64)
    policy = AbstentionPolicy(require_version_match=False)
    decision = AbstentionEvaluator().evaluate(claim, [evidence], documents, policy)
    assert decision.action is AbstentionAction.ABSTAIN
    codes = [reason.code for reason in decision.reasons]
    assert codes == ["citation_not_exact"]


def test_document_requirement_applies_without_exactness_requirement() -> None:
    _, _, claim, evidence, _ = setup()
    policy = AbstentionPolicy(require_exact_citations=False)
    decision = AbstentionEvaluator().evaluate(claim, [evidence], {}, policy)
    assert decision.action is AbstentionAction.ABSTAIN
    codes = [reason.code for reason in decision.reasons]
    assert codes == ["document_not_found"]


def test_semantic_assessment_required_abstains_for_not_evaluated() -> None:
    _, _, claim, evidence, documents = setup()
    policy = AbstentionPolicy(require_semantic_assessment=True)
    decision = AbstentionEvaluator().evaluate(claim, [evidence], documents, policy)
    assert decision.action is AbstentionAction.ABSTAIN
    codes = [reason.code for reason in decision.reasons]
    assert codes == ["semantic_assessment_missing", "insufficient_support"]


def test_semantic_support_responds_when_supplied() -> None:
    _, _, claim, evidence, documents = setup(
        relationship=EvidenceRelationship.SUPPORTS,
        relationship_source="human:annotator-1",
    )
    policy = AbstentionPolicy(require_semantic_assessment=True)
    decision = AbstentionEvaluator().evaluate(claim, [evidence], documents, policy)
    assert decision.action is AbstentionAction.RESPOND
    assert decision.supporting_evidence_count == 1
    assert decision.not_evaluated_count == 0
    assert "explicit evidence relationships" in decision.explanation


def test_contradicting_evidence_abstains() -> None:
    _, _, claim, evidence, documents = setup(
        relationship=EvidenceRelationship.CONTRADICTS,
        relationship_source="human:annotator-1",
    )
    policy = AbstentionPolicy(require_semantic_assessment=True)
    decision = AbstentionEvaluator().evaluate(claim, [evidence], documents, policy)
    assert decision.action is AbstentionAction.ABSTAIN
    codes = [reason.code for reason in decision.reasons]
    assert codes == ["insufficient_support", "contradicting_evidence"]
    assert decision.contradicting_evidence_count == 1


def test_insufficient_relationship_does_not_count_as_support() -> None:
    _, _, claim, evidence, documents = setup(
        relationship=EvidenceRelationship.INSUFFICIENT,
        relationship_source="human:annotator-1",
    )
    policy = AbstentionPolicy(require_semantic_assessment=True)
    decision = AbstentionEvaluator().evaluate(claim, [evidence], documents, policy)
    assert decision.action is AbstentionAction.ABSTAIN
    codes = [reason.code for reason in decision.reasons]
    assert codes == ["insufficient_support"]


def test_minimum_support_threshold_is_enforced() -> None:
    _, _, claim, evidence, documents = setup(
        relationship=EvidenceRelationship.SUPPORTS,
        relationship_source="human:annotator-1",
    )
    policy = AbstentionPolicy(
        require_semantic_assessment=True,
        minimum_supporting_evidence=2,
    )
    decision = AbstentionEvaluator().evaluate(claim, [evidence], documents, policy)
    assert decision.action is AbstentionAction.ABSTAIN
    codes = [reason.code for reason in decision.reasons]
    assert codes == ["insufficient_support"]


def test_maximum_contradiction_threshold_is_configurable() -> None:
    document, citation, claim, evidence, documents = setup(
        relationship=EvidenceRelationship.CONTRADICTS,
        relationship_source="human:annotator-1",
    )
    support = Evidence(
        evidence_id="e-2",
        claim_id=claim.claim_id,
        citation=citation,
        relationship=EvidenceRelationship.SUPPORTS,
        relationship_source="human:annotator-1",
    )
    policy = AbstentionPolicy(
        require_semantic_assessment=True,
        maximum_contradicting_evidence=1,
    )
    decision = AbstentionEvaluator().evaluate(claim, [evidence, support], documents, policy)
    assert decision.action is AbstentionAction.RESPOND
    assert decision.contradicting_evidence_count == 1
    assert decision.supporting_evidence_count == 1


def test_missing_semantic_assessment_when_one_of_two_is_unassessed() -> None:
    _, citation, claim, evidence, documents = setup(
        relationship=EvidenceRelationship.SUPPORTS,
        relationship_source="human:annotator-1",
    )
    unassessed = Evidence(
        evidence_id="e-2",
        claim_id=claim.claim_id,
        citation=citation,
    )
    policy = AbstentionPolicy(require_semantic_assessment=True)
    decision = AbstentionEvaluator().evaluate(claim, [evidence, unassessed], documents, policy)
    assert decision.action is AbstentionAction.ABSTAIN
    codes = [reason.code for reason in decision.reasons]
    assert codes == ["semantic_assessment_missing"]
    assert decision.not_evaluated_count == 1


def test_semantic_requirements_are_ignored_when_disabled() -> None:
    _, _, claim, evidence, documents = setup(
        relationship=EvidenceRelationship.SUPPORTS,
        relationship_source="human:annotator-1",
    )
    policy = AbstentionPolicy(require_semantic_assessment=False)
    decision = AbstentionEvaluator().evaluate(claim, [evidence], documents, policy)
    assert decision.action is AbstentionAction.RESPOND
    assert decision.supporting_evidence_count == 1


def test_claim_evidence_id_linking_is_checked() -> None:
    _, _, claim, evidence, documents = setup(claim_evidence_ids=("e-1",))
    assert (
        AbstentionEvaluator().evaluate(claim, [evidence], documents).action
        is AbstentionAction.RESPOND
    )
    missing_claim = Claim(
        claim_id="claim-1",
        text="Text.",
        evidence_ids=("e-1", "e-missing"),
    )
    with pytest.raises(EvidenceValidationError, match="missing"):
        AbstentionEvaluator().evaluate(missing_claim, [evidence], documents)
    with pytest.raises(EvidenceValidationError, match="extra"):
        AbstentionEvaluator().evaluate(
            Claim(claim_id="claim-1", text="Text.", evidence_ids=("e-2",)),
            [evidence],
            documents,
        )


def test_duplicate_and_foreign_evidence_are_rejected() -> None:
    _, _, claim, evidence, documents = setup()
    duplicate = Evidence(
        evidence_id="e-1",
        claim_id=claim.claim_id,
        citation=evidence.citation,
    )
    with pytest.raises(EvidenceValidationError, match="Duplicate"):
        AbstentionEvaluator().evaluate(claim, [evidence, duplicate], documents)
    foreign = Evidence(
        evidence_id="e-foreign",
        claim_id="other-claim",
        citation=evidence.citation,
    )
    with pytest.raises(EvidenceValidationError, match="references claim"):
        AbstentionEvaluator().evaluate(claim, [foreign], documents)


def test_invalid_evaluation_inputs_are_rejected() -> None:
    _, _, claim, evidence, documents = setup()
    with pytest.raises(TypeError, match="Claim"):
        AbstentionEvaluator().evaluate("not-a-claim", [evidence], documents)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="mapping"):
        AbstentionEvaluator().evaluate(claim, [evidence], [])  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="policy"):
        AbstentionEvaluator().evaluate(claim, [evidence], documents, "policy")  # type: ignore[arg-type]
    with pytest.raises(EvidenceValidationError, match="Evidence"):
        AbstentionEvaluator().evaluate(claim, ["not-evidence"], documents)  # type: ignore[list-item]
    with pytest.raises(TypeError, match="Document"):
        AbstentionEvaluator().evaluate(
            claim,
            [evidence],
            {evidence.citation.document_id: "not-a-document"},  # type: ignore[dict-item]
        )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"require_citations": 1},
        {"require_document_found": "yes"},
        {"require_version_match": None},
        {"require_exact_citations": 0},
        {"require_semantic_assessment": "no"},
        {"minimum_supporting_evidence": -1},
        {"minimum_supporting_evidence": True},
        {"minimum_supporting_evidence": 1.5},
        {"maximum_contradicting_evidence": -1},
        {"maximum_contradicting_evidence": "1"},
    ],
)
def test_policy_rejects_invalid_values(kwargs: dict[str, object]) -> None:
    with pytest.raises(AbstentionPolicyError):
        AbstentionPolicy(**kwargs)  # type: ignore[arg-type]


def test_decision_serialization_contains_policy_and_reasons() -> None:
    _, _, claim, evidence, documents = setup(quote="water")
    decision = AbstentionEvaluator().evaluate(claim, [evidence], documents)
    payload = decision.to_dict()
    assert payload["claim_id"] == "claim-1"
    assert payload["action"] == "ABSTAIN"
    assert payload["should_respond"] is False
    assert payload["reasons"][0]["code"] == "citation_not_exact"
    assert payload["reasons"][0]["verification_status"] == "QUOTE_MISMATCH"
    assert payload["policy"]["require_exact_citations"] is True
    assert payload["verifications"][0]["evidence_id"] == "e-1"
    assert "policy" in payload


def test_policy_serialization_and_evaluate_wrapper() -> None:
    _, _, claim, evidence, documents = setup()
    policy = AbstentionPolicy(require_semantic_assessment=False)
    decision = evaluate_abstention(claim, [evidence], documents, policy=policy)
    assert decision.action is AbstentionAction.RESPOND
    assert decision.policy is policy
    assert policy.to_dict()["minimum_supporting_evidence"] == 1


def test_custom_verifier_is_used() -> None:
    _, _, claim, evidence, documents = setup()

    class AlwaysMalformed(CitationVerifier):
        def verify(self, document, citation):  # type: ignore[no-untyped-def]
            result = super().verify(document, {"document_id": "broken"})
            return result

    decision = evaluate_abstention(
        claim,
        [evidence],
        documents,
        verifier=AlwaysMalformed(),
    )
    assert decision.action is AbstentionAction.ABSTAIN
    assert "malformed_citation" in [reason.code for reason in decision.reasons]
