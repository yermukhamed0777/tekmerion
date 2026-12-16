"""Tests for the versioned tekmerion.corpus file reader."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from tekmerion import Document, DocumentCorpus
from tekmerion.corpus import MAX_DOCUMENTS, MAX_TEXT_BYTES
from tekmerion.exceptions import SerializationError
from tekmerion.io import (
    CORPUS_KIND,
    DEFAULT_MAX_JSON_BYTES,
    SCHEMA_VERSION,
    corpus_from_payload,
    load_corpus_file,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FIXTURE = PROJECT_ROOT / "examples" / "fixtures" / "corpus.json"
EXPECTED_SNAPSHOT = "a15bf6dd17e918dfe30493278b9fc3d3c30a62fe3d233ef59c29119b77a31fd3"


def base_payload() -> dict[str, object]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_fixture_preserves_order_text_versions_and_snapshot() -> None:
    corpus = load_corpus_file(FIXTURE)
    assert corpus.snapshot_id == EXPECTED_SNAPSHOT
    assert corpus.document_count == 3
    assert corpus.total_text_bytes == 11
    assert [
        (document.document_id, document.version_id, document.text) for document in corpus.documents
    ] == [
        ("A", "v1", "aaaa"),
        ("A", "v2", "baa"),
        ("B", "v1", "aaaa"),
    ]
    assert corpus.documents[0].content_hash == corpus.documents[2].content_hash
    assert set(corpus.to_dict()) == {
        "snapshot_version",
        "snapshot_id",
        "document_count",
        "total_text_bytes",
    }
    serialized_summary = json.dumps(corpus.to_dict(), ensure_ascii=True)
    assert "aaaa" not in serialized_summary
    assert "baa" not in serialized_summary


def test_expected_snapshot_is_optional_and_validated() -> None:
    payload = base_payload()
    del payload["expected_snapshot_id"]
    assert corpus_from_payload(payload).snapshot_id == EXPECTED_SNAPSHOT

    payload = base_payload()
    payload["expected_snapshot_id"] = EXPECTED_SNAPSHOT.upper()
    assert corpus_from_payload(payload).snapshot_id == EXPECTED_SNAPSHOT

    payload = base_payload()
    payload["expected_snapshot_id"] = "0" * 64
    with pytest.raises(SerializationError, match="does not match"):
        corpus_from_payload(payload)

    payload = base_payload()
    payload["expected_snapshot_id"] = "not-a-snapshot"
    with pytest.raises(SerializationError, match="64-character"):
        corpus_from_payload(payload)


def test_supplied_content_hash_must_match_text() -> None:
    payload = base_payload()
    payload["documents"][0]["text"] = "aaab"  # type: ignore[index]
    with pytest.raises(SerializationError):
        corpus_from_payload(payload)


def test_reordering_with_stale_snapshot_is_rejected() -> None:
    payload = base_payload()
    payload["documents"] = list(reversed(payload["documents"]))  # type: ignore[arg-type]
    with pytest.raises(SerializationError, match="does not match"):
        corpus_from_payload(payload)


def test_duplicate_pairs_rejected_while_equal_text_distinct_ids_allowed() -> None:
    corpus = load_corpus_file(FIXTURE)
    assert corpus.documents[0].text == corpus.documents[2].text
    assert corpus.documents[0].document_id != corpus.documents[2].document_id

    payload = base_payload()
    payload["documents"][1] = copy.deepcopy(payload["documents"][0])  # type: ignore[index]
    with pytest.raises(SerializationError, match="duplicate"):
        corpus_from_payload(payload)

    payload = base_payload()
    conflicting = Document(document_id="A", version_id="v1", text="baa")
    payload["documents"][1]["document_id"] = "A"  # type: ignore[index]
    payload["documents"][1]["version_id"] = "v1"  # type: ignore[index]
    payload["documents"][1]["content_hash"] = conflicting.content_hash  # type: ignore[index]
    with pytest.raises(SerializationError, match="conflicting"):
        corpus_from_payload(payload)


def test_empty_corpus_is_valid_with_optional_expected_snapshot() -> None:
    payload = {
        "schema_version": SCHEMA_VERSION,
        "kind": CORPUS_KIND,
        "documents": [],
    }
    empty = corpus_from_payload(payload)
    assert empty.document_count == 0
    assert empty.snapshot_id == DocumentCorpus(()).snapshot_id

    payload["expected_snapshot_id"] = empty.snapshot_id
    assert corpus_from_payload(payload).document_count == 0


def test_malformed_nested_records_and_envelope_errors() -> None:
    for mutator in (
        lambda payload: payload.__setitem__("documents", {}),
        lambda payload: payload.pop("documents"),
        lambda payload: payload.__setitem__("unexpected", True),
        lambda payload: payload.__setitem__("schema_version", "2.0"),
        lambda payload: payload.__setitem__("kind", "tekmerion.document"),
        lambda payload: payload["documents"].__setitem__(0, "not-an-object"),
        lambda payload: payload["documents"][0].pop("text"),
        lambda payload: payload["documents"][0].__setitem__("text", 123),
        lambda payload: payload["documents"][0].__setitem__("extra", "sentinel"),
    ):
        payload = base_payload()
        mutator(payload)
        with pytest.raises(SerializationError):
            corpus_from_payload(payload)


def test_document_count_and_aggregate_text_boundaries() -> None:
    documents = [
        Document(document_id=f"doc-{index}", text="").to_dict() for index in range(MAX_DOCUMENTS)
    ]
    payload = {
        "schema_version": SCHEMA_VERSION,
        "kind": CORPUS_KIND,
        "documents": documents,
    }
    corpus = corpus_from_payload(payload)
    assert corpus.document_count == MAX_DOCUMENTS

    payload["documents"].append(Document(document_id="extra", text="").to_dict())
    with pytest.raises(SerializationError, match="at most 128"):
        corpus_from_payload(payload)

    exact_text = "a" * MAX_TEXT_BYTES
    payload = {
        "schema_version": SCHEMA_VERSION,
        "kind": CORPUS_KIND,
        "documents": [Document(document_id="exact", text=exact_text).to_dict()],
    }
    assert corpus_from_payload(payload).total_text_bytes == MAX_TEXT_BYTES
    payload["documents"][0] = Document(
        document_id="over",
        text=exact_text + "a",
    ).to_dict()
    with pytest.raises(SerializationError, match="exceeds"):
        corpus_from_payload(payload)


def test_corpus_file_utf8_file_limit_and_strict_json_failures(
    work_tmp: Path,
) -> None:
    malformed = work_tmp / "malformed.json"
    malformed.write_bytes(b"\xff\xfe")
    with pytest.raises(SerializationError):
        load_corpus_file(malformed)

    assert DEFAULT_MAX_JSON_BYTES == 16 * 1024 * 1024
    oversized = work_tmp / "oversized.json"
    oversized.write_bytes(b" " * (DEFAULT_MAX_JSON_BYTES + 1))
    with pytest.raises(SerializationError, match="exceeds"):
        load_corpus_file(oversized)

    for text in (
        '{"outer": {"key": 1, "key": 2}}',
        '{"value": NaN}',
        '{"value": Infinity}',
        "[" * 2000 + "]" * 2000,
    ):
        path = work_tmp / "strict-error.json"
        path.write_text(text, encoding="utf-8")
        with pytest.raises(SerializationError):
            load_corpus_file(path)
