"""Exception hierarchy for Tekmerion."""

from __future__ import annotations


class TekmerionError(Exception):
    """Base class for errors raised by Tekmerion."""


class ValidationError(TekmerionError, ValueError):
    """A Tekmerion record or operation input is invalid."""


class DocumentValidationError(ValidationError):
    """A document record is invalid or its content hash is inconsistent."""


class CitationFormatError(ValidationError):
    """A citation payload cannot be parsed as a well-formed citation."""


class ChunkValidationError(ValidationError):
    """A document chunk or chunk-local span is invalid, stale, or altered."""


class RetrievalValidationError(ValidationError):
    """A retrieval input or its document metadata is invalid."""


class ClaimValidationError(ValidationError):
    """A claim record is invalid."""


class EvidenceValidationError(ValidationError):
    """An evidence record is invalid."""


class AbstentionPolicyError(ValidationError):
    """An abstention policy is invalid."""


class EvaluationDatasetError(ValidationError):
    """An evaluation dataset is malformed or internally inconsistent."""


class SerializationError(ValidationError):
    """A JSON document cannot be parsed or serialized."""
