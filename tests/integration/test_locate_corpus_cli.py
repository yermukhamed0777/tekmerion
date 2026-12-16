"""Subprocess and privacy tests for the `tekmerion locate-corpus` command."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

import tekmerion.locate as locate_module
from tekmerion import (
    CitationVerificationResult,
    Document,
    DocumentCorpus,
    VerificationStatus,
)
from tekmerion.cli import main
from tekmerion.io import CORPUS_KIND, SCHEMA_VERSION, load_corpus_file
from tekmerion.io.json_io import load_query_string_file
from tekmerion.locate import locate_corpus

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CORPUS_FIXTURE = PROJECT_ROOT / "examples" / "fixtures" / "corpus.json"
QUERY_FIXTURE = PROJECT_ROOT / "examples" / "fixtures" / "corpus_query.json"
EXAMPLE = PROJECT_ROOT / "examples" / "corpus_locate.py"
EXPECTED_SNAPSHOT = "a15bf6dd17e918dfe30493278b9fc3d3c30a62fe3d233ef59c29119b77a31fd3"


def run_cli(
    *args: str,
    cwd: Path = PROJECT_ROOT,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "tekmerion", *args],
        cwd=cwd,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def load_example() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "corpus_locate_example_for_cli",
        EXAMPLE,
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def write_corpus_payload(path: Path, corpus: DocumentCorpus) -> None:
    payload = {
        "schema_version": SCHEMA_VERSION,
        "kind": CORPUS_KIND,
        "documents": [document.to_dict() for document in corpus.documents],
        "expected_snapshot_id": corpus.snapshot_id,
    }
    path.write_text(
        json.dumps(payload, ensure_ascii=True, indent=2),
        encoding="utf-8",
    )


def error_payload(result: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    assert result.returncode == 2
    assert result.stdout == ""
    assert "Traceback" not in result.stdout + result.stderr
    payload = json.loads(result.stderr)
    assert payload["kind"] == "tekmerion.cli_error"
    assert payload["command"] == "locate-corpus"
    return payload


def test_help_lists_locate_corpus_and_fixture_identity() -> None:
    top = run_cli("--help")
    assert top.returncode == 0
    assert "locate-corpus" in top.stdout
    help_result = run_cli("locate-corpus", "--help")
    assert help_result.returncode == 0
    assert "--query-file" in help_result.stdout
    assert "--limit" in help_result.stdout

    assert load_query_string_file(QUERY_FIXTURE) == "aa"
    assert load_corpus_file(CORPUS_FIXTURE).snapshot_id == EXPECTED_SNAPSHOT
    example = load_example()
    fixture_corpus = load_corpus_file(CORPUS_FIXTURE)
    assert fixture_corpus.documents == example.build_corpus().documents
    assert fixture_corpus.snapshot_id == example.build_corpus().snapshot_id


def test_cli_limits_truncation_and_last_hit(work_tmp: Path) -> None:
    corpus = load_corpus_file(CORPUS_FIXTURE)
    query = load_query_string_file(QUERY_FIXTURE)
    expected_by_limit = {
        3: locate_corpus(corpus, query, limit=3),
        4: locate_corpus(corpus, query, limit=4),
        7: locate_corpus(corpus, query, limit=7),
    }
    for limit in (3, 4, 7):
        result = run_cli(
            "locate-corpus",
            str(CORPUS_FIXTURE),
            "--query-file",
            str(QUERY_FIXTURE),
            "--limit",
            str(limit),
            cwd=work_tmp,
        )
        assert result.returncode == 0, result.stderr
        assert result.stderr == ""
        payload = json.loads(result.stdout)
        assert set(payload) == {
            "schema_version",
            "kind",
            "command",
            "snapshot_id",
            "offset_convention",
            "returned_count",
            "truncated",
            "hits",
        }
        assert payload["kind"] == "tekmerion.cli_result"
        assert payload["command"] == "locate-corpus"
        assert payload["snapshot_id"] == EXPECTED_SNAPSHOT
        assert payload["returned_count"] == limit
        assert payload == {
            **{"schema_version": "1.0", "kind": "tekmerion.cli_result", "command": "locate-corpus"},
            **expected_by_limit[limit].to_dict(),
        }
        assert all(
            set(hit)
            == {
                "document_ordinal",
                "document_content_hash",
                "start",
                "end",
                "status",
                "reason_code",
            }
            for hit in payload["hits"]
        )
        if limit == 3:
            assert payload["truncated"] is True
        elif limit == 4:
            assert payload["truncated"] is True
            assert (
                payload["hits"][-1]["document_ordinal"],
                payload["hits"][-1]["start"],
                payload["hits"][-1]["end"],
            ) == (1, 1, 3)
        else:
            assert payload["truncated"] is False
            assert [hit["document_ordinal"] for hit in payload["hits"]] == [0, 0, 0, 1, 2, 2, 2]
    assert list(work_tmp.iterdir()) == []

    default_result = run_cli(
        "locate-corpus",
        str(CORPUS_FIXTURE),
        "--query-file",
        str(QUERY_FIXTURE),
    )
    assert default_result.returncode == 0, default_result.stderr
    default_payload = json.loads(default_result.stdout)
    assert default_payload["returned_count"] == 7
    assert default_payload["truncated"] is False


def test_valid_zero_hit_result_exits_zero(work_tmp: Path) -> None:
    query_path = work_tmp / "zero-query.json"
    query_path.write_text(json.dumps("zz"), encoding="utf-8")
    result = run_cli(
        "locate-corpus",
        str(CORPUS_FIXTURE),
        "--query-file",
        str(query_path),
        "--limit",
        "4",
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["returned_count"] == 0
    assert payload["truncated"] is False
    assert payload["hits"] == []


def test_sentinel_success_output_has_no_raw_values(work_tmp: Path) -> None:
    sentinel = "CORPUS_CLI_SENTINEL"
    query = "QUERY_CLI_SENTINEL"
    document = Document(
        document_id=f"doc-{sentinel}",
        version_id=f"v-{sentinel}",
        title=f"title-{sentinel}",
        text=f"source-{sentinel} {query}",
    )
    corpus = DocumentCorpus((document,))
    corpus_path = work_tmp / "sentinel-corpus.json"
    query_path = work_tmp / "sentinel-query.json"
    write_corpus_payload(corpus_path, corpus)
    query_path.write_text(json.dumps(query), encoding="utf-8")
    result = run_cli(
        "locate-corpus",
        str(corpus_path),
        "--query-file",
        str(query_path),
        "--limit",
        "10",
    )
    assert result.returncode == 0, result.stderr
    streams = result.stdout + result.stderr
    for value in (sentinel, query):
        assert value not in streams
    payload = json.loads(result.stdout)
    assert payload["returned_count"] == 1
    assert payload["hits"][0]["status"] == "EXACT_MATCH"


def test_invalid_inputs_hide_nested_field_sentinels_and_paths(work_tmp: Path) -> None:
    sentinel = "NESTED_FIELD_SENTINEL"
    payload = json.loads(CORPUS_FIXTURE.read_text(encoding="utf-8"))
    payload["documents"][0][sentinel] = "unexpected"
    corpus_path = work_tmp / f"corpus-{sentinel}.json"
    corpus_path.write_text(json.dumps(payload), encoding="utf-8")

    nested = run_cli(
        "locate-corpus",
        str(corpus_path),
        "--query-file",
        str(QUERY_FIXTURE),
    )
    error = error_payload(nested)
    assert error["error_type"] == "RetrievalValidationError"
    assert error["message"] == "corpus file must be a readable Tekmerion corpus JSON file."
    assert sentinel not in nested.stdout + nested.stderr

    bad_query = work_tmp / f"query-{sentinel}.json"
    bad_query.write_text(sentinel, encoding="utf-8")
    query_error = run_cli(
        "locate-corpus",
        str(CORPUS_FIXTURE),
        "--query-file",
        str(bad_query),
    )
    query_payload = error_payload(query_error)
    assert query_payload["message"] == "query file must be a readable JSON string."
    assert sentinel not in query_error.stdout + query_error.stderr

    missing = run_cli(
        "locate-corpus",
        str(work_tmp / f"missing-{sentinel}.json"),
        "--query-file",
        str(QUERY_FIXTURE),
    )
    missing_payload = error_payload(missing)
    assert (
        missing_payload["message"] == "corpus file must be a readable Tekmerion corpus JSON file."
    )
    assert sentinel not in missing.stdout + missing.stderr

    limit_error = run_cli(
        "locate-corpus",
        str(CORPUS_FIXTURE),
        "--query-file",
        str(QUERY_FIXTURE),
        "--limit",
        sentinel,
    )
    limit_payload = error_payload(limit_error)
    assert limit_payload["message"] == "limit must be an integer from 1 through 1000."
    assert sentinel not in limit_error.stdout + limit_error.stderr


def test_forced_mismatch_exits_one_without_leaks(
    work_tmp: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sentinel = "FORCED_MISMATCH_SENTINEL"
    query = "QUERY_MISMATCH_SENTINEL"
    document = Document(
        document_id=f"doc-{sentinel}",
        version_id=f"v-{sentinel}",
        title=f"title-{sentinel}",
        text=f"source-{sentinel} {query}",
    )
    corpus = DocumentCorpus((document,))
    corpus_path = work_tmp / "mismatch-corpus.json"
    query_path = work_tmp / "mismatch-query.json"
    write_corpus_payload(corpus_path, corpus)
    query_path.write_text(json.dumps(query), encoding="utf-8")

    def forced(*args: object, **kwargs: object) -> CitationVerificationResult:
        return CitationVerificationResult(
            status=VerificationStatus.QUOTE_MISMATCH,
            reason_code="quoted_text_differs_from_source",
            message="forced mismatch",
        )

    monkeypatch.setattr(locate_module, "verify_citation", forced)
    assert (
        main(
            [
                "locate-corpus",
                str(corpus_path),
                "--query-file",
                str(query_path),
                "--limit",
                "10",
            ]
        )
        == 1
    )
    captured = capsys.readouterr()
    assert captured.err == ""
    payload = json.loads(captured.out)
    assert payload["returned_count"] == 1
    assert payload["hits"][0]["status"] == "QUOTE_MISMATCH"
    assert payload["hits"][0]["reason_code"] == "quoted_text_differs_from_source"
    for value in (sentinel, query):
        assert value not in captured.out + captured.err


def test_explicit_null_snapshot_fails_safely_with_sentinels(work_tmp: Path) -> None:
    sentinel = "EXPECTED_SNAPSHOT_SENTINEL"
    payload = json.loads(CORPUS_FIXTURE.read_text(encoding="utf-8"))
    payload["documents"] = list(reversed(payload["documents"]))
    payload["expected_snapshot_id"] = None
    payload["documents"][0]["title"] = f"title-{sentinel}"
    corpus_path = work_tmp / f"corpus-{sentinel}.json"
    corpus_path.write_text(json.dumps(payload), encoding="utf-8")
    query_path = work_tmp / f"query-{sentinel}.json"
    query_path.write_text(json.dumps(f"query-{sentinel}"), encoding="utf-8")
    result = run_cli(
        "locate-corpus",
        str(corpus_path),
        "--query-file",
        str(query_path),
        "--limit",
        "4",
    )
    error = error_payload(result)
    assert error["error_type"] == "RetrievalValidationError"
    assert sentinel not in result.stdout + result.stderr
