"""Subprocess tests for the `tekmerion verify-span` command."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tekmerion import Document
from tekmerion.io.json_io import document_to_payload

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = PROJECT_ROOT / "examples" / "fixtures"
DOCUMENT = FIXTURES / "offset_document.json"
QUERY = FIXTURES / "offset_query.json"
EXPECTED_BOUNDS = {
    "codepoint": {"start": 6, "end": 11},
    "utf8-byte": {"start": 10, "end": 20},
    "utf16-unit": {"start": 7, "end": 12},
}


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


def span_args(
    *,
    document: str | Path = DOCUMENT,
    query: str | Path = QUERY,
    unit: str = "utf8-byte",
    start: str = "10",
    end: str = "20",
) -> list[str]:
    return [
        "verify-span",
        str(document),
        "--query-file",
        str(query),
        "--unit",
        unit,
        "--start",
        start,
        "--end",
        end,
    ]


def test_all_three_units_verify_same_quote_and_bounds() -> None:
    for unit, span in EXPECTED_BOUNDS.items():
        result = run_cli(
            *span_args(
                unit=unit,
                start=str(span["start"]),
                end=str(span["end"]),
            )
        )
        assert result.returncode == 0, result.stderr
        assert result.stderr == ""
        payload = json.loads(result.stdout)
        assert payload["command"] == "verify-span"
        assert payload["status"] == "EXACT_MATCH"
        assert payload["reason_code"] == "exact_source_match"
        assert payload["offset_convention"] == (
            "zero-based Unicode code-point offsets with an exclusive end boundary"
        )
        assert payload["document_content_hash"] == (
            "80fdfdc24e9a524acdfbed7c38e4b5459e64a3c7ea6480647fc4b0fc64856547"
        )
        assert payload["bounds"] == EXPECTED_BOUNDS


def test_changed_query_at_valid_bounds_exits_one(tmp_path: Path) -> None:
    query = tmp_path / "changed-query.json"
    query.write_text(json.dumps("Қазақы", ensure_ascii=False), encoding="utf-8")
    result = run_cli(*span_args(query=query))
    assert result.returncode == 1
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["status"] == "QUOTE_MISMATCH"
    assert payload["reason_code"] == "quoted_text_differs_from_source"
    assert payload["bounds"] == EXPECTED_BOUNDS


def test_invalid_conversions_and_units_exit_two_with_empty_stdout() -> None:
    cases = [
        (span_args(unit="utf8-byte", start="2", end="20"), "RetrievalValidationError"),
        (span_args(unit="utf16-unit", start="2", end="12"), "RetrievalValidationError"),
        (span_args(unit="utf-8", start="10", end="20"), "RetrievalValidationError"),
        (span_args(unit="utf8-byte", start="10.0", end="20"), "ValueError"),
        (span_args(unit="utf8-byte", start="10", end="-1"), "RetrievalValidationError"),
        (span_args(unit="utf8-byte", start="19", end="10"), "RetrievalValidationError"),
    ]
    for args, expected_error_type in cases:
        result = run_cli(*args)
        assert result.returncode == 2
        assert result.stdout == ""
        assert "Traceback" not in result.stderr
        error = json.loads(result.stderr)
        assert error["kind"] == "tekmerion.cli_error"
        assert error["command"] == "verify-span"
        assert error["error_type"] == expected_error_type


def test_sentinel_values_and_paths_never_appear(tmp_path: Path) -> None:
    document_id = "SPAN_DOCUMENT_ID_SENTINEL_7b0a"
    version = "SPAN_VERSION_SENTINEL_1ce3"
    title = "SPAN_TITLE_SENTINEL_9d21"
    source_id = "SPAN_SOURCE_ID_SENTINEL_4a8e"
    source_url = "https://SPAN_SOURCE_URL_SENTINEL.example"
    query = "SPAN_QUERY_SENTINEL_3fbd"
    text = "prefix " + query + " suffix"
    doc = Document(
        document_id=document_id,
        version_id=version,
        text=text,
        title=title,
        source_id=source_id,
        source_url=source_url,
    )
    document_path = tmp_path / "SPAN_DOCUMENT_PATH_SENTINEL.json"
    document_path.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "kind": "tekmerion.document",
                "document": document_to_payload(doc),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    query_path = tmp_path / "SPAN_QUERY_PATH_SENTINEL.json"
    query_path.write_text(json.dumps(query), encoding="utf-8")
    start = len(b"prefix ")
    end = start + len(query.encode("utf-8"))
    result = run_cli(
        *span_args(
            document=document_path,
            query=query_path,
            start=str(start),
            end=str(end),
        )
    )
    assert result.returncode == 0, result.stderr
    combined = result.stdout + result.stderr
    for sentinel in (
        document_id,
        version,
        title,
        source_id,
        source_url,
        query,
        "SPAN_DOCUMENT_PATH_SENTINEL",
        "SPAN_QUERY_PATH_SENTINEL",
    ):
        assert sentinel not in combined
    assert str(document_path) not in combined
    assert str(query_path) not in combined
    invalid = run_cli(
        *span_args(
            document=document_path,
            query=query_path,
            unit="utf8-byte",
            start="0",
            end="0",
        )
    )
    assert invalid.returncode == 2
    assert invalid.stdout == ""
    error_combined = invalid.stdout + invalid.stderr
    for sentinel in (
        document_id,
        version,
        title,
        source_id,
        source_url,
        query,
        "SPAN_DOCUMENT_PATH_SENTINEL",
        "SPAN_QUERY_PATH_SENTINEL",
    ):
        assert sentinel not in error_combined


def test_existing_verify_command_remains_available() -> None:
    result = run_cli(
        "verify",
        str(FIXTURES / "water_document.json"),
        str(FIXTURES / "water_citation.json"),
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["result"]["status"] == "EXACT_MATCH"


def test_help_lists_verify_span_options() -> None:
    result = run_cli("verify-span", "--help")
    assert result.returncode == 0
    for option in ("--query-file", "--unit", "--start", "--end"):
        assert option in result.stdout


DOCUMENT_ERROR = "document must be a readable Tekmerion document JSON file."
QUERY_ERROR = "query file must be a readable JSON string."


def _valid_document_payload() -> dict[str, object]:
    payload = json.loads(DOCUMENT.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _loader_failure_case(
    case: str,
    tmp_path: Path,
) -> tuple[list[str], str, list[str]]:
    if case == "missing-document":
        directory = tmp_path / "PRIVATE_DOC_DIR_SENTINEL"
        directory.mkdir()
        path = directory / "PRIVATE_DOC_FILE_SENTINEL.json"
        sentinels = ["PRIVATE_DOC_DIR_SENTINEL", "PRIVATE_DOC_FILE_SENTINEL", str(path)]
        return span_args(document=path), DOCUMENT_ERROR, sentinels
    if case == "missing-query":
        directory = tmp_path / "PRIVATE_QUERY_DIR_SENTINEL"
        directory.mkdir()
        path = directory / "PRIVATE_QUERY_FILE_SENTINEL.json"
        sentinels = [
            "PRIVATE_QUERY_DIR_SENTINEL",
            "PRIVATE_QUERY_FILE_SENTINEL",
            str(path),
        ]
        return span_args(query=path), QUERY_ERROR, sentinels
    if case == "unexpected-document-field":
        directory = tmp_path / "PRIVATE_FIELD_DIR_SENTINEL"
        path = directory / "PRIVATE_FIELD_FILE_SENTINEL.json"
        payload = _valid_document_payload()
        document = payload["document"]
        assert isinstance(document, dict)
        document["PRIVATE_FIELD_SENTINEL"] = "PRIVATE_VALUE_SENTINEL"
        _write_json(path, payload)
        sentinels = [
            "PRIVATE_FIELD_DIR_SENTINEL",
            "PRIVATE_FIELD_FILE_SENTINEL",
            "PRIVATE_FIELD_SENTINEL",
            "PRIVATE_VALUE_SENTINEL",
            str(path),
        ]
        return span_args(document=path), DOCUMENT_ERROR, sentinels
    if case == "duplicate-document-key":
        directory = tmp_path / "PRIVATE_DUP_DOC_DIR_SENTINEL"
        directory.mkdir()
        path = directory / "PRIVATE_DUP_DOC_FILE_SENTINEL.json"
        path.write_text(
            '{"PRIVATE_DUP_DOC_KEY_SENTINEL":1,"PRIVATE_DUP_DOC_KEY_SENTINEL":2}',
            encoding="utf-8",
        )
        sentinels = [
            "PRIVATE_DUP_DOC_DIR_SENTINEL",
            "PRIVATE_DUP_DOC_FILE_SENTINEL",
            "PRIVATE_DUP_DOC_KEY_SENTINEL",
            str(path),
        ]
        return span_args(document=path), DOCUMENT_ERROR, sentinels
    if case == "invalid-utf8-document":
        directory = tmp_path / "PRIVATE_UTF8_DOC_DIR_SENTINEL"
        directory.mkdir()
        path = directory / "PRIVATE_UTF8_DOC_FILE_SENTINEL.json"
        path.write_bytes(b"\xff")
        sentinels = [
            "PRIVATE_UTF8_DOC_DIR_SENTINEL",
            "PRIVATE_UTF8_DOC_FILE_SENTINEL",
            str(path),
        ]
        return span_args(document=path), DOCUMENT_ERROR, sentinels
    if case == "invalid-utf8-query":
        directory = tmp_path / "PRIVATE_UTF8_QUERY_DIR_SENTINEL"
        directory.mkdir()
        path = directory / "PRIVATE_UTF8_QUERY_FILE_SENTINEL.json"
        path.write_bytes(b'"\xff"')
        sentinels = [
            "PRIVATE_UTF8_QUERY_DIR_SENTINEL",
            "PRIVATE_UTF8_QUERY_FILE_SENTINEL",
            str(path),
        ]
        return span_args(query=path), QUERY_ERROR, sentinels
    if case == "invalid-document-envelope":
        directory = tmp_path / "PRIVATE_ENV_DOC_DIR_SENTINEL"
        path = directory / "PRIVATE_ENV_DOC_FILE_SENTINEL.json"
        payload = _valid_document_payload()
        payload["PRIVATE_ENV_DOC_KEY_SENTINEL"] = "PRIVATE_ENV_DOC_VALUE_SENTINEL"
        _write_json(path, payload)
        sentinels = [
            "PRIVATE_ENV_DOC_DIR_SENTINEL",
            "PRIVATE_ENV_DOC_FILE_SENTINEL",
            "PRIVATE_ENV_DOC_KEY_SENTINEL",
            "PRIVATE_ENV_DOC_VALUE_SENTINEL",
            str(path),
        ]
        return span_args(document=path), DOCUMENT_ERROR, sentinels
    if case == "invalid-query-envelope":
        directory = tmp_path / "PRIVATE_ENV_QUERY_DIR_SENTINEL"
        path = directory / "PRIVATE_ENV_QUERY_FILE_SENTINEL.json"
        _write_json(
            path,
            {"PRIVATE_ENV_QUERY_KEY_SENTINEL": ("PRIVATE_ENV_QUERY_VALUE_SENTINEL")},
        )
        sentinels = [
            "PRIVATE_ENV_QUERY_DIR_SENTINEL",
            "PRIVATE_ENV_QUERY_FILE_SENTINEL",
            "PRIVATE_ENV_QUERY_KEY_SENTINEL",
            "PRIVATE_ENV_QUERY_VALUE_SENTINEL",
            str(path),
        ]
        return span_args(query=path), QUERY_ERROR, sentinels
    if case == "malformed-document-hash":
        directory = tmp_path / "PRIVATE_HASH_DIR_SENTINEL"
        path = directory / "PRIVATE_HASH_FILE_SENTINEL.json"
        payload = _valid_document_payload()
        document = payload["document"]
        assert isinstance(document, dict)
        document["content_hash"] = "PRIVATE_HASH_VALUE_SENTINEL"
        _write_json(path, payload)
        sentinels = [
            "PRIVATE_HASH_DIR_SENTINEL",
            "PRIVATE_HASH_FILE_SENTINEL",
            "PRIVATE_HASH_VALUE_SENTINEL",
            str(path),
        ]
        return span_args(document=path), DOCUMENT_ERROR, sentinels
    if case == "duplicate-query-key":
        directory = tmp_path / "PRIVATE_DUP_QUERY_DIR_SENTINEL"
        directory.mkdir()
        path = directory / "PRIVATE_DUP_QUERY_FILE_SENTINEL.json"
        path.write_text(
            '{"PRIVATE_DUP_QUERY_KEY_SENTINEL":1,"PRIVATE_DUP_QUERY_KEY_SENTINEL":2}',
            encoding="utf-8",
        )
        sentinels = [
            "PRIVATE_DUP_QUERY_DIR_SENTINEL",
            "PRIVATE_DUP_QUERY_FILE_SENTINEL",
            "PRIVATE_DUP_QUERY_KEY_SENTINEL",
            str(path),
        ]
        return span_args(query=path), QUERY_ERROR, sentinels
    raise AssertionError(case)


@pytest.mark.parametrize(
    "case",
    [
        "missing-document",
        "missing-query",
        "unexpected-document-field",
        "duplicate-document-key",
        "invalid-utf8-document",
        "invalid-utf8-query",
        "invalid-document-envelope",
        "invalid-query-envelope",
        "malformed-document-hash",
        "duplicate-query-key",
    ],
    ids=[
        "missing-document",
        "missing-query",
        "unexpected-document-field",
        "duplicate-document-key",
        "invalid-utf8-document",
        "invalid-utf8-query",
        "invalid-document-envelope",
        "invalid-query-envelope",
        "malformed-document-hash",
        "duplicate-query-key",
    ],
)
def test_loader_failures_stay_safe_and_do_not_echo_sentinels(
    tmp_path: Path,
    case: str,
) -> None:
    args, expected_message, sentinels = _loader_failure_case(case, tmp_path)
    result = run_cli(*args)
    assert result.returncode == 2
    assert result.stdout == ""
    assert "Traceback" not in result.stderr
    payload = json.loads(result.stderr)
    assert payload["kind"] == "tekmerion.cli_error"
    assert payload["command"] == "verify-span"
    assert payload["error_type"] == "RetrievalValidationError"
    assert payload["message"] == expected_message
    combined = result.stdout + result.stderr
    for sentinel in sentinels:
        assert sentinel not in combined
