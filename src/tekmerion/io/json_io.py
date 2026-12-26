"""Versioned JSON interchange with strict parsing and file-size limits."""

from __future__ import annotations

import json
import math
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import NoReturn

from tekmerion.batch import (
    CITATION_BATCH_KIND,
    CITATION_BATCH_SCHEMA_VERSION,
    MAX_BATCH_ITEMS,
    CitationBatch,
    CitationBatchItem,
)
from tekmerion.citations.models import Citation
from tekmerion.citations.spans import OFFSET_CONVENTION
from tekmerion.citations.verification import VerificationStatus
from tekmerion.corpus import MAX_DOCUMENTS, MAX_TEXT_BYTES, DocumentCorpus
from tekmerion.documents.hashing import is_sha256_hex
from tekmerion.documents.models import Document
from tekmerion.evaluation.runner import (
    EVALUATION_DATASET_KIND,
    EvaluationCase,
    EvaluationDataset,
)
from tekmerion.exceptions import SerializationError, ValidationError
from tekmerion.locate import MAX_LIMIT, CorpusLocateHit
from tekmerion.report import (
    ALLOWED_REPORT_REASON_CODES,
    CORPUS_REPORT_ALGORITHM,
    CORPUS_REPORT_ALGORITHM_VERSION,
    CORPUS_REPORT_KIND,
    CORPUS_REPORT_SCHEMA_VERSION,
    CorpusLocateReport,
)

SCHEMA_VERSION = "1.0"
DOCUMENT_KIND = "tekmerion.document"
CITATION_KIND = "tekmerion.citation"
CORPUS_KIND = "tekmerion.corpus"
DEFAULT_MAX_JSON_BYTES = 16 * 1024 * 1024
_READ_CHUNK_BYTES = 64 * 1024

_DOCUMENT_ENVELOPE_REQUIRED = ("schema_version", "kind", "document")
_CITATION_ENVELOPE_REQUIRED = ("schema_version", "kind", "citation")
_DATASET_REQUIRED = ("schema_version", "kind", "name", "cases")
_DATASET_OPTIONAL = ("description",)
_CORPUS_REQUIRED = ("schema_version", "kind", "documents")
_CORPUS_OPTIONAL = ("expected_snapshot_id",)
_CORPUS_REPORT_REQUIRED = (
    "schema_version",
    "kind",
    "algorithm",
    "algorithm_version",
    "requested_limit",
    "snapshot_id",
    "offset_convention",
    "returned_count",
    "truncated",
    "hits",
)
_CORPUS_REPORT_HIT_REQUIRED = (
    "document_ordinal",
    "document_content_hash",
    "start",
    "end",
    "status",
    "reason_code",
)
_CITATION_BATCH_REQUIRED = ("schema_version", "kind", "snapshot_id", "items")
_CITATION_BATCH_ITEM_REQUIRED = ("document_ordinal", "citation")
_CASE_REQUIRED = (
    "case_id",
    "category",
    "expected_accept",
    "expected_status",
    "document",
    "citation",
)


def _require_keys(
    obj: Mapping[str, object],
    path: str,
    required: tuple[str, ...],
    optional: tuple[str, ...] = (),
) -> None:
    allowed = set(required) | set(optional)
    for key in required:
        if key not in obj:
            raise SerializationError(f"{path}.{key}: required field is missing.")
    for key in obj:
        if key not in allowed:
            raise SerializationError(f"{path}: unknown field {key!r}.")


def _object(value: object, path: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise SerializationError(f"{path}: expected a JSON object.")
    return value


def _string(value: object, path: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise SerializationError(f"{path}: expected a non-empty string.")
    return value


def _optional_string(value: object, path: str) -> str | None:
    if value is None:
        return None
    return _string(value, path)


def _check_envelope(
    payload: object,
    *,
    expected_kind: str,
    required: tuple[str, ...],
    optional: tuple[str, ...] = (),
) -> Mapping[str, object]:
    obj = _object(payload, "$")
    _require_keys(obj, "$", required, optional)
    if obj["schema_version"] != SCHEMA_VERSION:
        raise SerializationError(
            f"$.schema_version: unsupported schema version {obj['schema_version']!r}; "
            f"this Tekmerion build supports {SCHEMA_VERSION!r}."
        )
    if obj["kind"] != expected_kind:
        raise SerializationError(f"$.kind: expected {expected_kind!r}; got {obj['kind']!r}.")
    return obj


def document_to_payload(document: Document) -> dict[str, object]:
    """Return the plain document payload included in a versioned envelope."""
    if not isinstance(document, Document):
        raise SerializationError("document must be a Document instance.")
    return document.to_dict()


def document_to_envelope(document: Document) -> dict[str, object]:
    """Return the versioned document file envelope."""
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": DOCUMENT_KIND,
        "document": document_to_payload(document),
    }


def document_from_payload(payload: object, *, path: str = "$.document") -> Document:
    """Parse a document payload, wrapping record errors with a JSON path."""
    try:
        return Document.from_dict(payload)
    except ValidationError as exc:
        raise SerializationError(f"{path}: {exc}") from exc


def corpus_from_payload(payload: object) -> DocumentCorpus:
    """Parse and validate a versioned ordered corpus payload."""
    obj = _check_envelope(
        payload,
        expected_kind=CORPUS_KIND,
        required=_CORPUS_REQUIRED,
        optional=_CORPUS_OPTIONAL,
    )
    documents_value = obj["documents"]
    if not isinstance(documents_value, list):
        raise SerializationError("$.documents: expected a JSON array.")
    if len(documents_value) > MAX_DOCUMENTS:
        raise SerializationError(f"$.documents: at most {MAX_DOCUMENTS} documents are supported.")
    if "expected_snapshot_id" in obj:
        expected_snapshot = _string(
            obj["expected_snapshot_id"],
            "$.expected_snapshot_id",
        )
        if not is_sha256_hex(expected_snapshot):
            raise SerializationError(
                "$.expected_snapshot_id: expected a 64-character hexadecimal SHA-256 value."
            )
    else:
        expected_snapshot = None
    try:
        corpus = DocumentCorpus(
            document_from_payload(
                document_value,
                path=f"$.documents[{index}]",
            )
            for index, document_value in enumerate(documents_value)
        )
    except SerializationError:
        raise
    except ValidationError as exc:
        raise SerializationError(f"$: {exc}") from exc
    if expected_snapshot is not None and expected_snapshot.lower() != corpus.snapshot_id:
        raise SerializationError(
            "$.expected_snapshot_id: does not match the recomputed corpus snapshot."
        )
    return corpus


def corpus_to_payload(corpus: DocumentCorpus) -> dict[str, object]:
    """Return the versioned corpus envelope with ordered payloads and snapshot."""
    if not isinstance(corpus, DocumentCorpus):
        raise SerializationError("corpus must be a DocumentCorpus instance.")
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": CORPUS_KIND,
        "documents": [document_to_payload(document) for document in corpus.documents],
        "expected_snapshot_id": corpus.snapshot_id,
    }


def corpus_to_json(corpus: DocumentCorpus, *, indent: int | None = 2) -> str:
    """Serialize a corpus deterministically to UTF-8 text with a trailing newline."""
    payload = corpus_to_payload(corpus)
    try:
        text = (
            json.dumps(
                payload,
                indent=indent,
                ensure_ascii=False,
                allow_nan=False,
            )
            + "\n"
        )
        text.encode("utf-8")
        return text
    except (TypeError, ValueError, OverflowError) as exc:
        raise SerializationError("Could not serialize corpus as finite UTF-8 JSON.") from exc


def corpus_to_bytes(
    corpus: DocumentCorpus,
    *,
    max_bytes: int = DEFAULT_MAX_JSON_BYTES,
) -> bytes:
    """Serialize a corpus to bounded UTF-8 JSON bytes."""
    limit = _validate_max_bytes(max_bytes)
    data = corpus_to_json(corpus).encode("utf-8")
    if len(data) > limit:
        raise SerializationError(
            f"serialized corpus exceeds the configured limit of {limit} bytes."
        )
    return data


def corpus_from_bytes(
    data: object,
    *,
    max_bytes: int = DEFAULT_MAX_JSON_BYTES,
) -> DocumentCorpus:
    """Parse a corpus from bounded strict UTF-8 JSON bytes."""
    limit = _validate_max_bytes(max_bytes)
    if not isinstance(data, (bytes, bytearray)):
        raise SerializationError("corpus data must be bytes.")
    raw = bytes(data)
    if len(raw) > limit:
        raise SerializationError(f"JSON file exceeds the configured limit of {limit} bytes.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise SerializationError("Could not decode JSON file as UTF-8.") from None
    return corpus_from_payload(_strict_json_loads(text))


def _report_int(value: object, path: str, *, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise SerializationError(f"{path}: expected an integer from {minimum} through {maximum}.")
    return value


def _report_hash(value: object, path: str) -> str:
    digest = _string(value, path)
    if not is_sha256_hex(digest):
        raise SerializationError(f"{path}: expected a 64-character hexadecimal SHA-256 value.")
    return digest


def corpus_report_from_payload(payload: object) -> CorpusLocateReport:
    """Parse a strict versioned bounded-corpus-search report."""
    obj = _check_envelope(
        payload,
        expected_kind=CORPUS_REPORT_KIND,
        required=_CORPUS_REPORT_REQUIRED,
    )
    if obj["schema_version"] != CORPUS_REPORT_SCHEMA_VERSION:
        raise SerializationError(
            f"$.schema_version: unsupported schema version {obj['schema_version']!r}."
        )
    if obj["algorithm"] != CORPUS_REPORT_ALGORITHM:
        raise SerializationError("$.algorithm: unsupported report algorithm.")
    if obj["algorithm_version"] != CORPUS_REPORT_ALGORITHM_VERSION:
        raise SerializationError("$.algorithm_version: unsupported algorithm version.")
    requested_limit = _report_int(
        obj["requested_limit"],
        "$.requested_limit",
        minimum=1,
        maximum=MAX_LIMIT,
    )
    returned_count = _report_int(
        obj["returned_count"],
        "$.returned_count",
        minimum=0,
        maximum=MAX_LIMIT,
    )
    truncated = obj["truncated"]
    if not isinstance(truncated, bool):
        raise SerializationError("$.truncated: expected a boolean.")
    snapshot_id = _report_hash(obj["snapshot_id"], "$.snapshot_id")
    offset_convention = _string(obj["offset_convention"], "$.offset_convention")
    if offset_convention != OFFSET_CONVENTION:
        raise SerializationError("$.offset_convention: unsupported offset convention.")
    hits_value = obj["hits"]
    if not isinstance(hits_value, list):
        raise SerializationError("$.hits: expected a JSON array.")
    if len(hits_value) != returned_count:
        raise SerializationError("$.returned_count: does not match the number of hits.")
    if returned_count > requested_limit:
        raise SerializationError("$.returned_count: exceeds the requested limit.")
    if truncated and returned_count != requested_limit:
        raise SerializationError(
            "$.truncated: true requires returned_count to equal requested_limit."
        )

    hits: list[CorpusLocateHit] = []
    previous_key: tuple[int, int, int] | None = None
    for index, hit_value in enumerate(hits_value):
        path = f"$.hits[{index}]"
        hit_obj = _object(hit_value, path)
        _require_keys(hit_obj, path, _CORPUS_REPORT_HIT_REQUIRED)
        ordinal = _report_int(
            hit_obj["document_ordinal"],
            f"{path}.document_ordinal",
            minimum=0,
            maximum=MAX_DOCUMENTS - 1,
        )
        content_hash = _report_hash(
            hit_obj["document_content_hash"],
            f"{path}.document_content_hash",
        )
        start = _report_int(
            hit_obj["start"],
            f"{path}.start",
            minimum=0,
            maximum=MAX_TEXT_BYTES,
        )
        end = _report_int(
            hit_obj["end"],
            f"{path}.end",
            minimum=0,
            maximum=MAX_TEXT_BYTES,
        )
        if end <= start:
            raise SerializationError(f"{path}.end: end must be greater than start.")
        status_value = _string(hit_obj["status"], f"{path}.status")
        try:
            status = VerificationStatus(status_value)
        except ValueError as exc:
            raise SerializationError(f"{path}.status: unsupported verification status.") from exc
        reason_code = _string(hit_obj["reason_code"], f"{path}.reason_code")
        if reason_code not in ALLOWED_REPORT_REASON_CODES[status]:
            raise SerializationError(f"{path}.reason_code: incompatible with the reported status.")
        order_key = (ordinal, start, end)
        if previous_key is not None and order_key <= previous_key:
            raise SerializationError(
                "$.hits: hits must be duplicate-free and ordered by document ordinal and span."
            )
        previous_key = order_key
        hits.append(
            CorpusLocateHit(
                document_ordinal=ordinal,
                document_content_hash=content_hash,
                start=start,
                end=end,
                status=status,
                reason_code=reason_code,
            )
        )
    return CorpusLocateReport(
        algorithm=CORPUS_REPORT_ALGORITHM,
        algorithm_version=CORPUS_REPORT_ALGORITHM_VERSION,
        requested_limit=requested_limit,
        snapshot_id=snapshot_id,
        offset_convention=offset_convention,
        returned_count=returned_count,
        truncated=truncated,
        hits=tuple(hits),
    )


def citation_batch_from_payload(payload: object) -> CitationBatch:
    """Parse a strict versioned supplied-citation batch envelope."""
    obj = _check_envelope(
        payload,
        expected_kind=CITATION_BATCH_KIND,
        required=_CITATION_BATCH_REQUIRED,
    )
    if obj["schema_version"] != CITATION_BATCH_SCHEMA_VERSION:
        raise SerializationError(
            f"$.schema_version: unsupported schema version {obj['schema_version']!r}."
        )
    snapshot_id = _report_hash(obj["snapshot_id"], "$.snapshot_id")
    items_value = obj["items"]
    if not isinstance(items_value, list):
        raise SerializationError("$.items: expected a JSON array.")
    if not 1 <= len(items_value) <= MAX_BATCH_ITEMS:
        raise SerializationError(f"$.items: expected between 1 and {MAX_BATCH_ITEMS} items.")
    items: list[CitationBatchItem] = []
    for index, item_value in enumerate(items_value):
        path = f"$.items[{index}]"
        item_obj = _object(item_value, path)
        _require_keys(item_obj, path, _CITATION_BATCH_ITEM_REQUIRED)
        ordinal = _report_int(
            item_obj["document_ordinal"],
            f"{path}.document_ordinal",
            minimum=0,
            maximum=MAX_DOCUMENTS - 1,
        )
        items.append(
            CitationBatchItem(
                document_ordinal=ordinal,
                citation=item_obj["citation"],
            )
        )
    return CitationBatch(snapshot_id=snapshot_id, items=tuple(items))


def citation_to_payload(citation: Citation) -> dict[str, object]:
    """Return a citation payload (for a well-formed Citation instance)."""
    if not isinstance(citation, Citation):
        raise SerializationError("citation must be a Citation instance.")
    return citation.to_dict()


def citation_to_envelope(citation: Citation) -> dict[str, object]:
    """Return the versioned citation file envelope."""
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": CITATION_KIND,
        "citation": citation_to_payload(citation),
    }


def _citation_payload_from_envelope(payload: object) -> object:
    obj = _check_envelope(
        payload,
        expected_kind=CITATION_KIND,
        required=_CITATION_ENVELOPE_REQUIRED,
    )
    return obj["citation"]


def evaluation_case_from_payload(value: object, *, path: str) -> EvaluationCase:
    """Parse one case; citation contents are intentionally left unvalidated."""
    obj = _object(value, path)
    _require_keys(obj, path, _CASE_REQUIRED)
    document_value = obj["document"]
    document = (
        None
        if document_value is None
        else document_from_payload(document_value, path=f"{path}.document")
    )
    try:
        return EvaluationCase(
            case_id=obj["case_id"],  # type: ignore[arg-type]
            category=obj["category"],  # type: ignore[arg-type]
            expected_accept=obj["expected_accept"],  # type: ignore[arg-type]
            expected_status=obj["expected_status"],  # type: ignore[arg-type]
            document=document,
            citation=obj["citation"],
        )
    except (TypeError, ValidationError) as exc:
        raise SerializationError(f"{path}: {exc}") from exc


def evaluation_dataset_from_payload(payload: object) -> EvaluationDataset:
    """Parse and validate an evaluation dataset payload."""
    obj = _check_envelope(
        payload,
        expected_kind=EVALUATION_DATASET_KIND,
        required=_DATASET_REQUIRED,
        optional=_DATASET_OPTIONAL,
    )
    name = _string(obj["name"], "$.name")
    description = _optional_string(obj.get("description"), "$.description")
    cases_value = obj["cases"]
    if not isinstance(cases_value, list):
        raise SerializationError("$.cases: expected a JSON array.")
    cases = [
        evaluation_case_from_payload(item, path=f"$.cases[{index}]")
        for index, item in enumerate(cases_value)
    ]
    try:
        return EvaluationDataset(
            name=name,
            description=description,
            cases=tuple(cases),
        )
    except ValidationError as exc:
        raise SerializationError(f"$: {exc}") from exc


_MAX_ECHOED_TOKEN_CHARS = 32


def _bounded_token_repr(token: str) -> str:
    """Return a length-bounded repr of an untrusted JSON token for diagnostics."""
    if len(token) <= _MAX_ECHOED_TOKEN_CHARS:
        return repr(token)
    head = token[:_MAX_ECHOED_TOKEN_CHARS]
    return f"{head!r}... ({len(token)} characters total)"


def _reject_constant(token: str) -> NoReturn:
    raise SerializationError(
        f"Non-standard JSON constant {_bounded_token_repr(token)} is not allowed; "
        "only finite JSON numbers are accepted."
    )


def _unique_object_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise SerializationError(f"Duplicate JSON object key: {key!r}.")
        result[key] = value
    return result


def _finite_json_float(token: str) -> float:
    try:
        value = float(token)
    except (ValueError, OverflowError) as exc:
        raise SerializationError(
            f"JSON number {_bounded_token_repr(token)} cannot be represented as a finite float."
        ) from exc
    if not math.isfinite(value):
        raise SerializationError(
            f"Non-finite JSON number {_bounded_token_repr(token)} is not allowed; "
            "only finite numbers are accepted."
        )
    return value


def _strict_json_loads(text: str) -> object:
    try:
        return json.loads(
            text,
            parse_constant=_reject_constant,
            parse_float=_finite_json_float,
            object_pairs_hook=_unique_object_pairs,
        )
    except SerializationError:
        raise
    except (ValueError, RecursionError) as exc:
        raise SerializationError(f"Invalid JSON: {exc}") from exc


def _validate_max_bytes(max_bytes: object) -> int:
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes <= 0:
        raise SerializationError("max_bytes must be a positive integer.")
    if max_bytes >= sys.maxsize:
        raise SerializationError("max_bytes is too large for this platform.")
    return max_bytes


def _read_json_file(
    path: str | Path,
    *,
    max_bytes: int = DEFAULT_MAX_JSON_BYTES,
) -> object:
    limit = _validate_max_bytes(max_bytes)
    remaining = limit + 1
    chunks: list[bytes] = []
    try:
        with Path(path).open("rb") as handle:
            while remaining > 0:
                chunk = handle.read(min(remaining, _READ_CHUNK_BYTES))
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
    except OSError:
        raise
    raw = b"".join(chunks)
    if len(raw) > limit:
        raise SerializationError(f"JSON file exceeds the configured limit of {limit} bytes.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise SerializationError(f"Could not decode JSON file as UTF-8: {exc}") from exc
    return _strict_json_loads(text)


def load_document_file(
    path: str | Path,
    *,
    max_bytes: int = DEFAULT_MAX_JSON_BYTES,
) -> Document:
    """Load a BOM-tolerant UTF-8 document file with a versioned envelope."""
    payload = _check_envelope(
        _read_json_file(path, max_bytes=max_bytes),
        expected_kind=DOCUMENT_KIND,
        required=_DOCUMENT_ENVELOPE_REQUIRED,
    )
    return document_from_payload(payload["document"], path="$.document")


def load_query_string_file(
    path: str | Path,
    *,
    max_bytes: int = DEFAULT_MAX_JSON_BYTES,
) -> str:
    """Load a bounded strict JSON file containing one string value."""
    value = _read_json_file(path, max_bytes=max_bytes)
    if not isinstance(value, str):
        raise SerializationError("query file must contain a single JSON string.")
    return value


def load_citation_payload_file(
    path: str | Path,
    *,
    max_bytes: int = DEFAULT_MAX_JSON_BYTES,
) -> object:
    """Load the raw citation payload from a citation file envelope.

    The envelope itself is validated. The citation payload is intentionally
    returned unvalidated so the verifier can report ``MALFORMED_CITATION``
    without an exception.
    """
    return _citation_payload_from_envelope(_read_json_file(path, max_bytes=max_bytes))


def load_evaluation_dataset_file(
    path: str | Path,
    *,
    max_bytes: int = DEFAULT_MAX_JSON_BYTES,
) -> EvaluationDataset:
    """Load a versioned evaluation dataset file."""
    return evaluation_dataset_from_payload(_read_json_file(path, max_bytes=max_bytes))


def load_corpus_file(
    path: str | Path,
    *,
    max_bytes: int = DEFAULT_MAX_JSON_BYTES,
) -> DocumentCorpus:
    """Load a strict bounded versioned corpus file."""
    return corpus_from_payload(_read_json_file(path, max_bytes=max_bytes))


def load_corpus_report_file(
    path: str | Path,
    *,
    max_bytes: int = DEFAULT_MAX_JSON_BYTES,
) -> CorpusLocateReport:
    """Load a strict bounded versioned corpus report file."""
    return corpus_report_from_payload(_read_json_file(path, max_bytes=max_bytes))


def load_citation_batch_file(
    path: str | Path,
    *,
    max_bytes: int = DEFAULT_MAX_JSON_BYTES,
) -> CitationBatch:
    """Load a strict bounded versioned supplied-citation batch."""
    return citation_batch_from_payload(_read_json_file(path, max_bytes=max_bytes))
