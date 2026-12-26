"""Tekmerion: provider-independent citation integrity and evidence infrastructure."""

from tekmerion._version import __version__
from tekmerion.batch import (
    CitationBatch,
    CitationBatchItem,
    CitationBatchItemResult,
    CitationBatchResult,
    verify_citation_batch,
)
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
from tekmerion.corpus_import import (
    CorpusBuildResult,
    CorpusSource,
    build_corpus,
    write_corpus_file,
)
from tekmerion.documents.chunks import DocumentChunk, chunk_document, map_chunk_span
from tekmerion.documents.hashing import HASH_ENCODING_CONVENTION, hash_text
from tekmerion.documents.models import Document
from tekmerion.drift import (
    CitationDriftBatchItemResult,
    CitationDriftBatchResult,
    CitationDriftResult,
    DriftMatch,
    check_citation_drift,
    check_citation_drift_batch,
)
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
from tekmerion.external_citations import (
    EXTERNAL_CITATION_KIND,
    EXTERNAL_CITATION_SCHEMA_VERSION,
    ExternalCitation,
    ExternalCitationVerification,
    external_citation_from_payload,
    load_external_citation_file,
    verify_external_citation,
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
from tekmerion.ranking import (
    DEFAULT_SPAN_SELECTION,
    DEFAULT_WINDOW_CODEPOINTS,
    MAX_WINDOW_CODEPOINTS,
    MIN_WINDOW_CODEPOINTS,
    RANKING_KIND,
    RANKING_SCHEMA_VERSION,
    SPAN_SELECTIONS,
    RankedHit,
    RankedSearchResult,
    rank_corpus,
    rank_metrics,
)
from tekmerion.report import (
    CorpusLocateReport,
    CorpusReportReplay,
    replay_corpus_report,
)
from tekmerion.retrieval import iter_literal_citations
from tekmerion.span_units import (
    SPAN_UNITS,
    ConvertedOffsetSpan,
    OffsetSpanVerification,
    SpanBounds,
    SpanUnit,
    convert_offset_span,
    verify_offset_span,
)

__all__ = [
    "AbstentionAction",
    "AbstentionDecision",
    "AbstentionEvaluator",
    "AbstentionPolicy",
    "AbstentionPolicyError",
    "AbstentionReason",
    "Citation",
    "CitationFormatError",
    "CitationBatch",
    "CitationBatchItem",
    "CitationBatchItemResult",
    "CitationBatchResult",
    "CitationDriftResult",
    "CitationDriftBatchItemResult",
    "CitationDriftBatchResult",
    "CitationVerificationResult",
    "CitationVerifier",
    "ConvertedOffsetSpan",
    "CorpusBuildResult",
    "CorpusLocateHit",
    "CorpusLocateResult",
    "CorpusLocateReport",
    "CorpusReportReplay",
    "CorpusSource",
    "ChunkValidationError",
    "Claim",
    "Document",
    "DocumentChunk",
    "DocumentCorpus",
    "DriftMatch",
    "DocumentValidationError",
    "EvaluationCase",
    "EvaluationDataset",
    "EvaluationDatasetError",
    "EvaluationReport",
    "Evidence",
    "EvidenceRelationship",
    "EvidenceValidationError",
    "EXTERNAL_CITATION_KIND",
    "EXTERNAL_CITATION_SCHEMA_VERSION",
    "ExternalCitation",
    "ExternalCitationVerification",
    "HASH_ENCODING_CONVENTION",
    "LocateHit",
    "LocateResult",
    "OFFSET_CONVENTION",
    "OffsetSpanVerification",
    "RetrievalValidationError",
    "SPAN_UNITS",
    "SerializationError",
    "SpanBounds",
    "SpanUnit",
    "TekmerionError",
    "ValidationError",
    "VerificationStatus",
    "__version__",
    "build_corpus",
    "evaluate_abstention",
    "chunk_document",
    "check_citation_drift",
    "check_citation_drift_batch",
    "convert_offset_span",
    "external_citation_from_payload",
    "hash_text",
    "iter_literal_citations",
    "locate_literal_citations",
    "locate_corpus",
    "load_external_citation_file",
    "map_chunk_span",
    "run_evaluation",
    "replay_corpus_report",
    "verify_citation",
    "verify_citation_batch",
    "verify_external_citation",
    "verify_offset_span",
    "write_corpus_file",
    "DEFAULT_SPAN_SELECTION",
    "DEFAULT_WINDOW_CODEPOINTS",
    "MAX_WINDOW_CODEPOINTS",
    "MIN_WINDOW_CODEPOINTS",
    "RANKING_KIND",
    "RANKING_SCHEMA_VERSION",
    "SPAN_SELECTIONS",
    "RankedHit",
    "RankedSearchResult",
    "rank_corpus",
    "rank_metrics",
]
