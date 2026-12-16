"""Tekmerion: provider-independent citation integrity and evidence infrastructure."""

from tekmerion._version import __version__
from tekmerion.citations.models import Citation
from tekmerion.citations.spans import OFFSET_CONVENTION
from tekmerion.citations.verification import (
    CitationVerificationResult,
    CitationVerifier,
    VerificationStatus,
    verify_citation,
)
from tekmerion.claims.models import Claim
from tekmerion.corpus import DocumentCorpus
from tekmerion.documents.chunks import DocumentChunk, chunk_document, map_chunk_span
from tekmerion.documents.hashing import HASH_ENCODING_CONVENTION, hash_text
from tekmerion.documents.models import Document
from tekmerion.evaluation.runner import (
    EvaluationCase,
    EvaluationDataset,
    EvaluationReport,
    run_evaluation,
)
from tekmerion.evidence.models import Evidence
from tekmerion.evidence.relationships import EvidenceRelationship
from tekmerion.exceptions import (
    AbstentionPolicyError,
    ChunkValidationError,
    CitationFormatError,
    DocumentValidationError,
    EvaluationDatasetError,
    EvidenceValidationError,
    RetrievalValidationError,
    SerializationError,
    TekmerionError,
    ValidationError,
)
from tekmerion.locate import (
    CorpusLocateHit,
    CorpusLocateResult,
    LocateHit,
    LocateResult,
    locate_corpus,
    locate_literal_citations,
)
from tekmerion.policies.abstention import (
    AbstentionAction,
    AbstentionDecision,
    AbstentionEvaluator,
    AbstentionPolicy,
    AbstentionReason,
    evaluate_abstention,
)
from tekmerion.report import (
    CorpusLocateReport,
    CorpusReportReplay,
    replay_corpus_report,
)
from tekmerion.retrieval import iter_literal_citations

__all__ = [
    "AbstentionAction",
    "AbstentionDecision",
    "AbstentionEvaluator",
    "AbstentionPolicy",
    "AbstentionPolicyError",
    "AbstentionReason",
    "Citation",
    "CitationFormatError",
    "CitationVerificationResult",
    "CitationVerifier",
    "CorpusLocateHit",
    "CorpusLocateResult",
    "CorpusLocateReport",
    "CorpusReportReplay",
    "ChunkValidationError",
    "Claim",
    "Document",
    "DocumentChunk",
    "DocumentCorpus",
    "DocumentValidationError",
    "EvaluationCase",
    "EvaluationDataset",
    "EvaluationDatasetError",
    "EvaluationReport",
    "Evidence",
    "EvidenceRelationship",
    "EvidenceValidationError",
    "HASH_ENCODING_CONVENTION",
    "LocateHit",
    "LocateResult",
    "OFFSET_CONVENTION",
    "RetrievalValidationError",
    "SerializationError",
    "TekmerionError",
    "ValidationError",
    "VerificationStatus",
    "__version__",
    "evaluate_abstention",
    "chunk_document",
    "hash_text",
    "iter_literal_citations",
    "locate_literal_citations",
    "locate_corpus",
    "map_chunk_span",
    "run_evaluation",
    "replay_corpus_report",
    "verify_citation",
]
