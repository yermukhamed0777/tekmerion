"""Structured, configurable abstention for evidence-backed responses."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import Enum

from tekmerion._validation import (
    require_bool,
    require_non_negative_int,
)
from tekmerion.citations.verification import (
    CitationVerificationResult,
    CitationVerifier,
    VerificationStatus,
)
from tekmerion.claims.models import Claim
from tekmerion.documents.models import Document
from tekmerion.evidence.models import Evidence
from tekmerion.evidence.relationships import EvidenceRelationship
from tekmerion.exceptions import (
    AbstentionPolicyError,
    EvidenceValidationError,
    ValidationError,
)


class AbstentionAction(str, Enum):
    """Whether an evidence-backed response should be produced or withheld."""

    RESPOND = "RESPOND"
    ABSTAIN = "ABSTAIN"


@dataclass(frozen=True)
class AbstentionPolicy:
    """Requirements that must hold before a response may be produced.

    The flags are cumulative prerequisites for offering an evidence-backed
    answer. Disabling a specific check while still requiring exact citations
    does not make a non-exact citation acceptable: an exact match presupposes
    that the document, version, span, and quote checks succeeded.
    """

    require_citations: bool = True
    require_document_found: bool = True
    require_version_match: bool = True
    require_exact_citations: bool = True
    require_semantic_assessment: bool = False
    minimum_supporting_evidence: int = 1
    maximum_contradicting_evidence: int = 0

    def __post_init__(self) -> None:
        try:
            for name in (
                "require_citations",
                "require_document_found",
                "require_version_match",
                "require_exact_citations",
                "require_semantic_assessment",
            ):
                object.__setattr__(
                    self,
                    name,
                    require_bool(getattr(self, name), name),
                )
            object.__setattr__(
                self,
                "minimum_supporting_evidence",
                require_non_negative_int(
                    self.minimum_supporting_evidence,
                    "minimum_supporting_evidence",
                ),
            )
            object.__setattr__(
                self,
                "maximum_contradicting_evidence",
                require_non_negative_int(
                    self.maximum_contradicting_evidence,
                    "maximum_contradicting_evidence",
                ),
            )
        except ValidationError as exc:
            raise AbstentionPolicyError(str(exc)) from exc

    def to_dict(self) -> dict[str, object]:
        return {
            "require_citations": self.require_citations,
            "require_document_found": self.require_document_found,
            "require_version_match": self.require_version_match,
            "require_exact_citations": self.require_exact_citations,
            "require_semantic_assessment": self.require_semantic_assessment,
            "minimum_supporting_evidence": self.minimum_supporting_evidence,
            "maximum_contradicting_evidence": self.maximum_contradicting_evidence,
        }


@dataclass(frozen=True)
class AbstentionReason:
    """One structured reason for withholding a response."""

    code: str
    message: str
    evidence_id: str | None = None
    verification_status: VerificationStatus | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "code": self.code,
            "message": self.message,
            "evidence_id": self.evidence_id,
            "verification_status": (
                None if self.verification_status is None else self.verification_status.value
            ),
        }


@dataclass(frozen=True)
class EvidenceVerification:
    """Deterministic verification result for one supplied evidence item."""

    evidence_id: str
    claim_id: str
    relationship: EvidenceRelationship
    result: CitationVerificationResult

    def to_dict(self) -> dict[str, object]:
        return {
            "evidence_id": self.evidence_id,
            "claim_id": self.claim_id,
            "relationship": self.relationship.value,
            "result": self.result.to_dict(),
        }


@dataclass(frozen=True)
class AbstentionDecision:
    """Structured response/withhold decision, without a truth label for the claim."""

    claim_id: str
    action: AbstentionAction
    reasons: tuple[AbstentionReason, ...]
    explanation: str
    verifications: tuple[EvidenceVerification, ...]
    supporting_evidence_count: int
    contradicting_evidence_count: int
    not_evaluated_count: int
    policy: AbstentionPolicy

    @property
    def should_respond(self) -> bool:
        return self.action is AbstentionAction.RESPOND

    def to_dict(self) -> dict[str, object]:
        return {
            "claim_id": self.claim_id,
            "action": self.action.value,
            "should_respond": self.should_respond,
            "reasons": [reason.to_dict() for reason in self.reasons],
            "explanation": self.explanation,
            "verifications": [verification.to_dict() for verification in self.verifications],
            "supporting_evidence_count": self.supporting_evidence_count,
            "contradicting_evidence_count": self.contradicting_evidence_count,
            "not_evaluated_count": self.not_evaluated_count,
            "policy": self.policy.to_dict(),
        }


class AbstentionEvaluator:
    """Apply deterministic checks and explicit semantic policy to a claim."""

    def __init__(self, verifier: CitationVerifier | None = None) -> None:
        self._verifier = verifier if verifier is not None else CitationVerifier()

    def evaluate(
        self,
        claim: Claim,
        evidence: Iterable[Evidence],
        documents: Mapping[str, Document],
        policy: AbstentionPolicy | None = None,
    ) -> AbstentionDecision:
        """Return a structured respond/abstain decision.

        The evaluator does not decide whether a claim is true. It reports
        whether the selected citation and evidence requirements are satisfied
        and explains any requirement that caused withholding.
        """
        if not isinstance(claim, Claim):
            raise TypeError("claim must be a Claim instance.")
        if not isinstance(documents, Mapping):
            raise TypeError("documents must be a mapping of document_id to Document.")
        if policy is None:
            policy = AbstentionPolicy()
        if not isinstance(policy, AbstentionPolicy):
            raise TypeError("policy must be an AbstentionPolicy instance.")

        items = tuple(evidence)
        seen_ids: set[str] = set()
        for item in items:
            if not isinstance(item, Evidence):
                raise EvidenceValidationError("evidence must contain Evidence instances.")
            if item.evidence_id in seen_ids:
                raise EvidenceValidationError(
                    f"Duplicate evidence_id {item.evidence_id!r} in evaluation input."
                )
            seen_ids.add(item.evidence_id)
            if item.claim_id != claim.claim_id:
                raise EvidenceValidationError(
                    f"Evidence {item.evidence_id!r} references claim "
                    f"{item.claim_id!r}, not {claim.claim_id!r}."
                )
        if claim.evidence_ids:
            declared = set(claim.evidence_ids)
            supplied = {item.evidence_id for item in items}
            if declared != supplied:
                missing = sorted(declared - supplied)
                extra = sorted(supplied - declared)
                raise EvidenceValidationError(
                    "Supplied evidence does not match claim.evidence_ids; "
                    f"missing={missing}, extra={extra}."
                )

        verifications: list[EvidenceVerification] = []
        reasons: list[AbstentionReason] = []

        if not items and policy.require_citations:
            reasons.append(
                AbstentionReason(
                    code="no_citations",
                    message="The policy requires citations, but no evidence was supplied.",
                )
            )

        for item in items:
            citation = item.citation
            document_id = citation.document_id
            document: Document | None = None
            if isinstance(document_id, str):
                candidate = documents.get(document_id)
                if candidate is not None and not isinstance(candidate, Document):
                    raise TypeError("documents mapping values must be Document instances or None.")
                document = candidate
            result = self._verifier.verify(document=document, citation=citation)
            verifications.append(
                EvidenceVerification(
                    evidence_id=item.evidence_id,
                    claim_id=item.claim_id,
                    relationship=item.relationship,
                    result=result,
                )
            )

            status = result.status
            if status is VerificationStatus.MALFORMED_CITATION:
                reasons.append(
                    AbstentionReason(
                        code="malformed_citation",
                        message=(
                            "A malformed citation cannot be deterministically verified "
                            f"({result.reason_code})."
                        ),
                        evidence_id=item.evidence_id,
                        verification_status=status,
                    )
                )
                continue
            if status is VerificationStatus.DOCUMENT_NOT_FOUND and policy.require_document_found:
                reasons.append(
                    AbstentionReason(
                        code="document_not_found",
                        message="The policy requires the cited document to be available.",
                        evidence_id=item.evidence_id,
                        verification_status=status,
                    )
                )
            if status is VerificationStatus.VERSION_MISMATCH and policy.require_version_match:
                reasons.append(
                    AbstentionReason(
                        code="version_mismatch",
                        message="The policy requires the expected source version.",
                        evidence_id=item.evidence_id,
                        verification_status=status,
                    )
                )
            if policy.require_exact_citations and status is not VerificationStatus.EXACT_MATCH:
                if status in (
                    VerificationStatus.INVALID_SPAN,
                    VerificationStatus.QUOTE_MISMATCH,
                ):
                    reasons.append(
                        AbstentionReason(
                            code="citation_not_exact",
                            message=(
                                "The policy requires an exact source match, but the "
                                f"citation verification status is {status.value}."
                            ),
                            evidence_id=item.evidence_id,
                            verification_status=status,
                        )
                    )
                elif (
                    status is VerificationStatus.DOCUMENT_NOT_FOUND
                    and not policy.require_document_found
                ) or (
                    status is VerificationStatus.VERSION_MISMATCH
                    and not policy.require_version_match
                ):
                    reasons.append(
                        AbstentionReason(
                            code="citation_not_exact",
                            message=(
                                "The policy requires an exact source match; an earlier "
                                f"prerequisite check returned {status.value}."
                            ),
                            evidence_id=item.evidence_id,
                            verification_status=status,
                        )
                    )

        supporting = sum(item.relationship is EvidenceRelationship.SUPPORTS for item in items)
        contradicting = sum(item.relationship is EvidenceRelationship.CONTRADICTS for item in items)
        not_evaluated = sum(
            item.relationship is EvidenceRelationship.NOT_EVALUATED for item in items
        )

        if policy.require_semantic_assessment:
            for item in items:
                if item.relationship is EvidenceRelationship.NOT_EVALUATED:
                    reasons.append(
                        AbstentionReason(
                            code="semantic_assessment_missing",
                            message=(
                                "The policy requires an explicit semantic relationship, "
                                "but this evidence item is NOT_EVALUATED."
                            ),
                            evidence_id=item.evidence_id,
                        )
                    )
            if supporting < policy.minimum_supporting_evidence:
                reasons.append(
                    AbstentionReason(
                        code="insufficient_support",
                        message=(
                            f"The policy requires at least "
                            f"{policy.minimum_supporting_evidence} supporting evidence "
                            f"item(s); found {supporting}."
                        ),
                    )
                )
            if contradicting > policy.maximum_contradicting_evidence:
                reasons.append(
                    AbstentionReason(
                        code="contradicting_evidence",
                        message=(
                            f"The policy allows at most "
                            f"{policy.maximum_contradicting_evidence} contradicting "
                            f"evidence item(s); found {contradicting}."
                        ),
                    )
                )

        action = AbstentionAction.ABSTAIN if reasons else AbstentionAction.RESPOND
        if action is AbstentionAction.ABSTAIN:
            codes: list[str] = []
            for reason in reasons:
                if reason.code not in codes:
                    codes.append(reason.code)
            explanation = (
                "Response withheld because the selected policy requirements were "
                f"not satisfied ({', '.join(codes)}). Abstention is not proof that "
                "the claim is false."
            )
        else:
            explanation = (
                "The selected policy requirements were satisfied by the supplied "
                "evidence. This decision concerns citation checks and explicit "
                "evidence relationships, not the factual truth of the claim."
            )
        return AbstentionDecision(
            claim_id=claim.claim_id,
            action=action,
            reasons=tuple(reasons),
            explanation=explanation,
            verifications=tuple(verifications),
            supporting_evidence_count=supporting,
            contradicting_evidence_count=contradicting,
            not_evaluated_count=not_evaluated,
            policy=policy,
        )


def evaluate_abstention(
    claim: Claim,
    evidence: Iterable[Evidence],
    documents: Mapping[str, Document],
    policy: AbstentionPolicy | None = None,
    verifier: CitationVerifier | None = None,
) -> AbstentionDecision:
    """Convenience wrapper around ``AbstentionEvaluator.evaluate``."""
    return AbstentionEvaluator(verifier=verifier).evaluate(
        claim=claim,
        evidence=evidence,
        documents=documents,
        policy=policy,
    )
