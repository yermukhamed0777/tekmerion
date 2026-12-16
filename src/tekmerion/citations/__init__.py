"""Citation records, span checks, and deterministic verification."""

from tekmerion.citations.models import Citation
from tekmerion.citations.spans import OFFSET_CONVENTION, source_text_at, span_issue
from tekmerion.citations.verification import (
    CitationVerificationResult,
    CitationVerifier,
    VerificationStatus,
    verify_citation,
)

__all__ = [
    "Citation",
    "CitationVerificationResult",
    "CitationVerifier",
    "OFFSET_CONVENTION",
    "VerificationStatus",
    "source_text_at",
    "span_issue",
    "verify_citation",
]
