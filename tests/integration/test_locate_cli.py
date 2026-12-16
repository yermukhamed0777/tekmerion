"""Subprocess and safety tests for the bounded `tekmerion locate` command."""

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
    Citation,
    CitationVerificationResult,
    Document,
    VerificationStatus,
    verify_citation,
)
from tekmerion.cli import main
from tekmerion.io.json_io import (
    DEFAULT_MAX_JSON_BYTES,
    document_to_envelope,
    load_document_file,
    load_query_string_file,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
WATER_DOCUMENT = PROJECT_ROOT / "examples" / "fixtures" / "water_document.json"
WATER_QUERY = PROJECT_ROOT / "examples" / "fixtures" / "water_query.json"
CHUNK_EXAMPLE = PROJECT_ROOT / "examples" / "chunked_citation.py"

DOC_ID_SENTINEL = "DOC_ID_SENTINEL_4c1e"
TITLE_SENTINEL = "TITLE_SENTINEL_8f2b"
SOURCE_SENTINEL = "SOURCE_SENTINEL_1a7d"
QUERY_SENTINEL = "QUERY_SENTINEL_6e3c"
LIMIT_SENTINEL = "LIMIT_SENTINEL_2b9a"
MISSING_SENTINEL = "MISSING_SENTINEL_9d40"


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


def write_document(path: Path, document: Document) -> None:
    path.write_text(
        json.dumps(document_to_envelope(document), ensure_ascii=True),
        encoding="utf-8",
    )


def write_query(path: Path, query: str) -> None:
    path.write_text(json.dumps(query, ensure_ascii=True), encoding="utf-8")


def error_payload(result: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    assert result.returncode == 2
    assert result.stdout == ""
    assert "Traceback" not in result.stdout + result.stderr
    payload = json.loads(result.stderr)
    assert payload["kind"] == "tekmerion.cli_error"
    assert payload["command"] == "locate"
    return payload


def load_chunk_example() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "chunked_citation_fixture",
        CHUNK_EXAMPLE,
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_help_lists_locate_and_its_options() -> None:
    top = run_cli("--help")
    assert top.returncode == 0
    assert "locate" in top.stdout
    help_result = run_cli("locate", "--help")
    assert help_result.returncode == 0
    assert "--query-file" in help_result.stdout
    assert "--limit" in help_result.stdout


def test_water_fixture_returns_exact_span_and_no_files(work_tmp: Path) -> None:
    result = run_cli(
        "locate",
        str(WATER_DOCUMENT),
        "--query-file",
        str(WATER_QUERY),
        "--limit",
        "10",
        cwd=work_tmp,
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert list(work_tmp.iterdir()) == []
    payload = json.loads(result.stdout)
    assert set(payload) == {
        "schema_version",
        "kind",
        "command",
        "document_content_hash",
        "offset_convention",
        "returned_count",
        "truncated",
        "hits",
    }
    assert payload["kind"] == "tekmerion.cli_result"
    assert payload["command"] == "locate"
    assert payload["returned_count"] == 1
    assert payload["truncated"] is False
    assert payload["hits"] == [
        {
            "start": 0,
            "end": 19,
            "status": "EXACT_MATCH",
            "reason_code": "exact_source_match",
        }
    ]

    document = load_document_file(WATER_DOCUMENT)
    query = load_query_string_file(WATER_QUERY)
    assert payload["document_content_hash"] == document.content_hash
    citation = Citation(
        document_id=document.document_id,
        document_hash=document.content_hash,
        start=0,
        end=19,
        quote=query,
    )
    assert verify_citation(document, citation).status is VerificationStatus.EXACT_MATCH


def test_cross_window_example_now_finds_20_80(work_tmp: Path) -> None:
    fixture = load_chunk_example()
    document = fixture.build_example_document()
    query = document.text[fixture.CROSS_WINDOW_START : fixture.CROSS_WINDOW_END]
    document_path = work_tmp / "chunk-document.json"
    query_path = work_tmp / "chunk-query.json"
    write_document(document_path, document)
    write_query(query_path, query)

    result = run_cli(
        "locate",
        str(document_path),
        "--query-file",
        str(query_path),
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["returned_count"] == 1
    assert payload["truncated"] is False
    assert payload["hits"] == [
        {
            "start": 20,
            "end": 80,
            "status": "EXACT_MATCH",
            "reason_code": "exact_source_match",
        }
    ]
    assert document.text not in result.stdout
    assert query not in result.stdout


def test_overlap_limits_and_truncation_through_cli(work_tmp: Path) -> None:
    document = Document(document_id="doc", text="aaaa")
    document_path = work_tmp / "document.json"
    query_path = work_tmp / "query.json"
    write_document(document_path, document)
    write_query(query_path, "aa")

    two = run_cli(
        "locate",
        str(document_path),
        "--query-file",
        str(query_path),
        "--limit",
        "2",
    )
    assert two.returncode == 0, two.stderr
    payload_two = json.loads(two.stdout)
    assert [(hit["start"], hit["end"]) for hit in payload_two["hits"]] == [(0, 2), (1, 3)]
    assert payload_two["returned_count"] == 2
    assert payload_two["truncated"] is True

    three = run_cli(
        "locate",
        str(document_path),
        "--query-file",
        str(query_path),
        "--limit",
        "3",
    )
    assert three.returncode == 0, three.stderr
    payload_three = json.loads(three.stdout)
    assert [(hit["start"], hit["end"]) for hit in payload_three["hits"]] == [(0, 2), (1, 3), (2, 4)]
    assert payload_three["returned_count"] == 3
    assert payload_three["truncated"] is False


@pytest.mark.parametrize(
    ("text", "query"),
    [
        ("", "a"),
        ("abc", "z"),
    ],
    ids=["empty-document", "no-match"],
)
def test_empty_and_no_match_are_successful(
    work_tmp: Path,
    text: str,
    query: str,
) -> None:
    document_path = work_tmp / "document.json"
    query_path = work_tmp / "query.json"
    write_document(document_path, Document(document_id="doc", text=text))
    write_query(query_path, query)
    result = run_cli(
        "locate",
        str(document_path),
        "--query-file",
        str(query_path),
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["hits"] == []
    assert payload["returned_count"] == 0
    assert payload["truncated"] is False


def test_query_file_preserves_escaped_crlf_and_whitespace_only_query(
    work_tmp: Path,
) -> None:
    document = Document(document_id="doc", text="a\r\nb\r\na  b")
    document_path = work_tmp / "document.json"
    write_document(document_path, document)
    crlf_query = work_tmp / "crlf-query.json"
    space_query = work_tmp / "space-query.json"
    write_query(crlf_query, "\r\n")
    write_query(space_query, "  ")

    crlf = run_cli(
        "locate",
        str(document_path),
        "--query-file",
        str(crlf_query),
    )
    assert crlf.returncode == 0, crlf.stderr
    assert [(hit["start"], hit["end"]) for hit in json.loads(crlf.stdout)["hits"]] == [
        (1, 3),
        (4, 6),
    ]

    spaces = run_cli(
        "locate",
        str(document_path),
        "--query-file",
        str(space_query),
    )
    assert spaces.returncode == 0, spaces.stderr
    assert [(hit["start"], hit["end"]) for hit in json.loads(spaces.stdout)["hits"]] == [(7, 9)]


def test_success_and_failure_streams_do_not_leak_sentinels(work_tmp: Path) -> None:
    document = Document(
        document_id=DOC_ID_SENTINEL,
        title=TITLE_SENTINEL,
        source_id=SOURCE_SENTINEL,
        text=f"prefix {QUERY_SENTINEL} suffix {SOURCE_SENTINEL}",
    )
    document_path = work_tmp / "document.json"
    query_path = work_tmp / "query.json"
    write_document(document_path, document)
    write_query(query_path, QUERY_SENTINEL)

    success = run_cli(
        "locate",
        str(document_path),
        "--query-file",
        str(query_path),
    )
    assert success.returncode == 0, success.stderr
    streams = success.stdout + success.stderr
    for sentinel in (
        DOC_ID_SENTINEL,
        TITLE_SENTINEL,
        SOURCE_SENTINEL,
        QUERY_SENTINEL,
    ):
        assert sentinel not in streams

    bad_query_path = work_tmp / f"query-{QUERY_SENTINEL}.json"
    bad_query_path.write_text(QUERY_SENTINEL, encoding="utf-8")
    failure = run_cli(
        "locate",
        str(document_path),
        "--query-file",
        str(bad_query_path),
    )
    error_payload(failure)
    streams = failure.stdout + failure.stderr
    for sentinel in (
        DOC_ID_SENTINEL,
        TITLE_SENTINEL,
        SOURCE_SENTINEL,
        QUERY_SENTINEL,
    ):
        assert sentinel not in streams


@pytest.mark.parametrize(
    ("target", "bad_name"),
    [
        ("document", "bad-document.json"),
        ("query", "bad-query.json"),
    ],
)
def test_malformed_utf8_is_safe_error(
    work_tmp: Path,
    target: str,
    bad_name: str,
) -> None:
    document_path = work_tmp / "document.json"
    query_path = work_tmp / "query.json"
    write_document(document_path, Document(document_id="doc", text="abc"))
    write_query(query_path, "a")
    if target == "document":
        document_path = work_tmp / bad_name
        document_path.write_bytes(b"\xff\xfe")
    else:
        query_path = work_tmp / bad_name
        query_path.write_bytes(b"\xff\xfe")
    result = run_cli(
        "locate",
        str(document_path),
        "--query-file",
        str(query_path),
    )
    payload = error_payload(result)
    assert payload["error_type"] == "RetrievalValidationError"


def test_missing_files_are_safe_errors_without_path_leak(work_tmp: Path) -> None:
    query_path = work_tmp / "query.json"
    write_query(query_path, "a")
    missing = work_tmp / f"missing-{MISSING_SENTINEL}.json"
    result = run_cli(
        "locate",
        str(missing),
        "--query-file",
        str(query_path),
    )
    payload = error_payload(result)
    assert payload["error_type"] == "RetrievalValidationError"
    assert MISSING_SENTINEL not in result.stdout + result.stderr


def test_invalid_file_types_and_non_string_query_are_safe(work_tmp: Path) -> None:
    document = Document(document_id="doc", text="abc")
    document_path = work_tmp / "document.json"
    query_path = work_tmp / "query.json"
    write_document(document_path, document)
    write_query(query_path, "a")

    directory_document = run_cli(
        "locate",
        str(work_tmp),
        "--query-file",
        str(query_path),
    )
    assert error_payload(directory_document)["error_type"] == "RetrievalValidationError"

    object_query = work_tmp / "object-query.json"
    object_query.write_text("{}", encoding="utf-8")
    non_string_query = run_cli(
        "locate",
        str(document_path),
        "--query-file",
        str(object_query),
    )
    assert error_payload(non_string_query)["error_type"] == "RetrievalValidationError"

    string_document = work_tmp / "string-document.json"
    string_document.write_text('"not a document"', encoding="utf-8")
    wrong_document = run_cli(
        "locate",
        str(string_document),
        "--query-file",
        str(query_path),
    )
    assert error_payload(wrong_document)["error_type"] == "RetrievalValidationError"


def test_empty_query_string_is_safe_error(work_tmp: Path) -> None:
    document_path = work_tmp / "document.json"
    query_path = work_tmp / "query.json"
    write_document(document_path, Document(document_id="doc", text="abc"))
    write_query(query_path, "")
    result = run_cli(
        "locate",
        str(document_path),
        "--query-file",
        str(query_path),
    )
    payload = error_payload(result)
    assert payload["error_type"] in {"RetrievalValidationError", "SerializationError"}


@pytest.mark.parametrize(
    ("target", "value"),
    [
        ("query", "\ud800"),
        ("query", "\udc00"),
        ("document_id", "\ud800"),
        ("document_id", "\udc00"),
    ],
    ids=["query-high", "query-low", "document-id-high", "document-id-low"],
)
def test_unpaired_surrogates_are_safe_errors(
    work_tmp: Path,
    target: str,
    value: str,
) -> None:
    text_sentinel = "TEXT_SURROGATE_SENTINEL"
    document = Document(
        document_id="doc",
        text=f"prefix {text_sentinel}",
    )
    query = "prefix"
    if target == "query":
        query = f"{value}{QUERY_SENTINEL}"
    else:
        document = Document(
            document_id=f"{value}{DOC_ID_SENTINEL}",
            text=f"prefix {text_sentinel}",
        )
    document_path = work_tmp / "document.json"
    query_path = work_tmp / "query.json"
    write_document(document_path, document)
    write_query(query_path, query)
    result = run_cli(
        "locate",
        str(document_path),
        "--query-file",
        str(query_path),
    )
    payload = error_payload(result)
    assert payload["error_type"] == "RetrievalValidationError"
    streams = result.stdout + result.stderr
    for sentinel in (
        QUERY_SENTINEL,
        DOC_ID_SENTINEL,
        text_sentinel,
    ):
        assert sentinel not in streams


def test_excessive_query_file_size_is_safe_error(work_tmp: Path) -> None:
    document_path = work_tmp / "document.json"
    query_path = work_tmp / "oversized-query.json"
    write_document(document_path, Document(document_id="doc", text="abc"))
    query_path.write_bytes(b'"' + b"a" * DEFAULT_MAX_JSON_BYTES + b'"')
    result = run_cli(
        "locate",
        str(document_path),
        "--query-file",
        str(query_path),
    )
    payload = error_payload(result)
    assert payload["error_type"] == "RetrievalValidationError"


@pytest.mark.parametrize(
    "limit",
    ["0", "1001", "-1", "1.0", "true", "1_0", "", "9" * 5000, LIMIT_SENTINEL],
    ids=[
        "zero",
        "too-large",
        "negative",
        "float",
        "boolean",
        "underscore",
        "empty",
        "huge",
        "sentinel",
    ],
)
def test_bad_limits_use_safe_structured_errors(work_tmp: Path, limit: str) -> None:
    document_path = work_tmp / "document.json"
    query_path = work_tmp / "query.json"
    write_document(document_path, Document(document_id="doc", text="abc"))
    write_query(query_path, "a")
    result = run_cli(
        "locate",
        str(document_path),
        "--query-file",
        str(query_path),
        "--limit",
        limit,
    )
    payload = error_payload(result)
    assert payload["error_type"] == "RetrievalValidationError"
    assert payload["message"] == "limit must be an integer from 1 through 1000."
    if limit == LIMIT_SENTINEL:
        assert LIMIT_SENTINEL not in result.stdout + result.stderr


def test_forced_verifier_mismatch_exits_one_and_is_reported(
    work_tmp: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    document = Document(document_id="doc", text=f"prefix {QUERY_SENTINEL}")
    document_path = work_tmp / "document.json"
    query_path = work_tmp / "query.json"
    write_document(document_path, document)
    write_query(query_path, QUERY_SENTINEL)

    def forced_mismatch(*args: object, **kwargs: object) -> CitationVerificationResult:
        return CitationVerificationResult(
            status=VerificationStatus.QUOTE_MISMATCH,
            reason_code="quoted_text_differs_from_source",
            message="forced mismatch",
        )

    monkeypatch.setattr(locate_module, "verify_citation", forced_mismatch)
    assert (
        main(
            [
                "locate",
                str(document_path),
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
    assert payload["hits"] == [
        {
            "start": 7,
            "end": 7 + len(QUERY_SENTINEL),
            "status": "QUOTE_MISMATCH",
            "reason_code": "quoted_text_differs_from_source",
        }
    ]
    assert QUERY_SENTINEL not in captured.out + captured.err
