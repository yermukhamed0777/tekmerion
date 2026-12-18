"""Subprocess tests for the `tekmerion verify-batch` command."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from tekmerion import Document, DocumentCorpus
from tekmerion.io import CORPUS_KIND, SCHEMA_VERSION

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CORPUS_FIXTURE = PROJECT_ROOT / "examples" / "fixtures" / "corpus.json"
MIXED_FIXTURE = PROJECT_ROOT / "examples" / "fixtures" / "citations_mixed.json"
ALL_VALID_FIXTURE = PROJECT_ROOT / "examples" / "fixtures" / "citations_all_valid.json"
EXPECTED_SNAPSHOT = "a15bf6dd17e918dfe30493278b9fc3d3c30a62fe3d233ef59c29119b77a31fd3"


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "tekmerion", *args],
        cwd=PROJECT_ROOT,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def write_corpus(path: Path, corpus: DocumentCorpus) -> None:
    payload = {
        "schema_version": SCHEMA_VERSION,
        "kind": CORPUS_KIND,
        "documents": [document.to_dict() for document in corpus.documents],
        "expected_snapshot_id": corpus.snapshot_id,
    }
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_payload(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def error_payload(result: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    assert result.returncode == 2
    assert result.stdout == ""
    assert "Traceback" not in result.stdout + result.stderr
    payload = json.loads(result.stderr)
    assert payload["kind"] == "tekmerion.cli_error"
    assert payload["command"] == "verify-batch"
    return payload


def test_help_lists_verify_batch() -> None:
    result = run_cli("--help")
    assert result.returncode == 0
    assert "verify-batch" in result.stdout


def test_all_valid_fixture_exits_zero() -> None:
    result = run_cli(
        "verify-batch",
        str(CORPUS_FIXTURE),
        str(ALL_VALID_FIXTURE),
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["command"] == "verify-batch"
    assert payload["total"] == 3
    assert payload["all_exact"] is True
    assert payload["counts"] == {
        "EXACT_MATCH": 3,
        "DOCUMENT_NOT_FOUND": 0,
        "VERSION_MISMATCH": 0,
        "INVALID_SPAN": 0,
        "QUOTE_MISMATCH": 0,
        "MALFORMED_CITATION": 0,
    }
    assert [item["index"] for item in payload["items"]] == [0, 1, 2]
    assert [item["document_ordinal"] for item in payload["items"]] == [0, 1, 2]
    assert all(
        item["status"] == "EXACT_MATCH" and item["reason_code"] == "exact_source_match"
        for item in payload["items"]
    )


def test_mixed_fixture_exits_one_with_exact_rows() -> None:
    result = run_cli(
        "verify-batch",
        str(CORPUS_FIXTURE),
        str(MIXED_FIXTURE),
    )
    assert result.returncode == 1, result.stderr
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["total"] == 6
    assert payload["all_exact"] is False
    assert payload["counts"] == {
        "EXACT_MATCH": 1,
        "DOCUMENT_NOT_FOUND": 1,
        "VERSION_MISMATCH": 1,
        "INVALID_SPAN": 1,
        "QUOTE_MISMATCH": 1,
        "MALFORMED_CITATION": 1,
    }
    assert [(item["status"], item["reason_code"]) for item in payload["items"]] == [
        ("EXACT_MATCH", "exact_source_match"),
        ("DOCUMENT_NOT_FOUND", "document_id_mismatch"),
        ("VERSION_MISMATCH", "document_version_mismatch"),
        ("INVALID_SPAN", "reversed_span"),
        ("QUOTE_MISMATCH", "quoted_text_differs_from_source"),
        ("MALFORMED_CITATION", "missing_field"),
    ]


def test_changed_valid_corpus_snapshot_stops_verification(
    work_tmp: Path,
) -> None:
    changed = DocumentCorpus(
        (
            Document(document_id="A", text="aaaab", version_id="v1"),
            Document(document_id="A", text="baa", version_id="v2"),
            Document(document_id="B", text="aaaa", version_id="v1"),
        )
    )
    changed_path = work_tmp / "changed-corpus.json"
    write_corpus(changed_path, changed)
    result = run_cli(
        "verify-batch",
        str(changed_path),
        str(ALL_VALID_FIXTURE),
    )
    error = error_payload(result)
    assert error["error_type"] == "RetrievalValidationError"
    assert "snapshot" in error["message"]


def test_strict_duplicate_json_keys_are_rejected(work_tmp: Path) -> None:
    sentinel = "DUPLICATE_KEY_SENTINEL"
    text = ALL_VALID_FIXTURE.read_text(encoding="utf-8")
    needle = f'  "snapshot_id": "{EXPECTED_SNAPSHOT}",\n'
    assert needle in text
    duplicate = work_tmp / f"duplicate-{sentinel}.json"
    duplicate.write_text(text.replace(needle, needle + needle, 1), encoding="utf-8")
    result = run_cli(
        "verify-batch",
        str(CORPUS_FIXTURE),
        str(duplicate),
    )
    error = error_payload(result)
    assert error["error_type"] == "RetrievalValidationError"
    assert sentinel not in result.stdout + result.stderr


def test_excessive_batch_size_is_rejected(work_tmp: Path) -> None:
    payload = load_payload(ALL_VALID_FIXTURE)
    payload["items"] = [copy.deepcopy(payload["items"][0]) for _ in range(1001)]
    path = work_tmp / "too-many-items.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    result = run_cli(
        "verify-batch",
        str(CORPUS_FIXTURE),
        str(path),
    )
    error = error_payload(result)
    assert error["error_type"] == "RetrievalValidationError"


def test_sentinel_privacy_across_success_failure_and_invalid_envelope(
    work_tmp: Path,
) -> None:
    path_sentinel = "SENTINEL_BATCH_PATH"
    identity_sentinel = "SENTINEL_IDENTITY"
    metadata_sentinel = "SENTINEL_METADATA"
    quote_sentinel = "SENTINEL_QUOTE_TEXT"
    citation_id_sentinel = "SENTINEL_CITATION_ID"
    unknown_sentinel = "SENTINEL_UNKNOWN_FIELD"
    text = f"prefix {quote_sentinel} suffix"
    start = text.index(quote_sentinel)
    document = Document(
        document_id=identity_sentinel,
        text=text,
        title=metadata_sentinel,
        source_id=f"source-{metadata_sentinel}",
        version_id="v1",
    )
    corpus = DocumentCorpus((document,))
    corpus_path = work_tmp / f"corpus-{path_sentinel}.json"
    write_corpus(corpus_path, corpus)
    exact_citation = {
        "citation_id": citation_id_sentinel,
        "document_id": identity_sentinel,
        "document_hash": document.content_hash,
        "document_version": "v1",
        "start": start,
        "end": start + len(quote_sentinel),
        "quote": quote_sentinel,
    }
    batch_payload = {
        "schema_version": "1.0",
        "kind": "tekmerion.citation_batch",
        "snapshot_id": corpus.snapshot_id,
        "items": [{"document_ordinal": 0, "citation": exact_citation}],
    }
    batch_path = work_tmp / f"batch-{path_sentinel}.json"
    batch_path.write_text(json.dumps(batch_payload), encoding="utf-8")
    success = run_cli("verify-batch", str(corpus_path), str(batch_path))
    assert success.returncode == 0, success.stderr
    assert success.stderr == ""
    assert json.loads(success.stdout)["all_exact"] is True
    sentinels = (
        path_sentinel,
        identity_sentinel,
        metadata_sentinel,
        quote_sentinel,
        citation_id_sentinel,
        unknown_sentinel,
    )
    for sentinel in sentinels:
        assert sentinel not in success.stdout + success.stderr

    failure_payload = copy.deepcopy(batch_payload)
    failure_payload["items"].append(
        {
            "document_ordinal": 0,
            "citation": {**exact_citation, unknown_sentinel: "unexpected"},
        }
    )
    failure_path = work_tmp / f"batch-failure-{path_sentinel}.json"
    failure_path.write_text(json.dumps(failure_payload), encoding="utf-8")
    failure = run_cli("verify-batch", str(corpus_path), str(failure_path))
    assert failure.returncode == 1, failure.stderr
    assert failure.stderr == ""
    assert json.loads(failure.stdout)["all_exact"] is False
    for sentinel in sentinels:
        assert sentinel not in failure.stdout + failure.stderr

    invalid_payload = copy.deepcopy(batch_payload)
    invalid_payload[unknown_sentinel] = unknown_sentinel
    invalid_path = work_tmp / f"batch-invalid-{path_sentinel}.json"
    invalid_path.write_text(json.dumps(invalid_payload), encoding="utf-8")
    invalid = run_cli("verify-batch", str(corpus_path), str(invalid_path))
    error = error_payload(invalid)
    assert error["error_type"] == "RetrievalValidationError"
    for sentinel in sentinels:
        assert sentinel not in invalid.stdout + invalid.stderr
