"""Subprocess tests for the `tekmerion verify-external` command."""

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
EXTERNAL = FIXTURES / "external_utf16.json"
EXTERNAL_ERROR = "external citation file must be a readable Tekmerion external citation JSON file."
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


def valid_payload() -> dict[str, object]:
    payload = json.loads(EXTERNAL.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def write_payload(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_external_fixture_verifies_fixture_document() -> None:
    result = run_cli("verify-external", str(DOCUMENT), str(EXTERNAL))
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["command"] == "verify-external"
    assert payload["status"] == "EXACT_MATCH"
    assert payload["reason_code"] == "exact_source_match"
    assert payload["unit"] == "utf16-unit"
    assert payload["document_content_hash"] == (
        "80fdfdc24e9a524acdfbed7c38e4b5459e64a3c7ea6480647fc4b0fc64856547"
    )
    assert payload["bounds"] == EXPECTED_BOUNDS
    assert "Қазақ" not in result.stdout
    assert "offset-example" not in result.stdout


@pytest.mark.parametrize("unit", EXPECTED_BOUNDS)
def test_all_three_units_verify_same_external_citation(
    tmp_path: Path,
    unit: str,
) -> None:
    payload = valid_payload()
    citation = payload["citation"]
    assert isinstance(citation, dict)
    citation["unit"] = unit
    citation["start"] = EXPECTED_BOUNDS[unit]["start"]
    citation["end"] = EXPECTED_BOUNDS[unit]["end"]
    path = tmp_path / "external-unit.json"
    write_payload(path, payload)
    result = run_cli("verify-external", str(DOCUMENT), str(path))
    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)
    assert output["unit"] == unit
    assert output["bounds"] == EXPECTED_BOUNDS


@pytest.mark.parametrize(
    ("field", "value", "status", "reason", "has_bounds"),
    [
        (
            "document_version",
            "stale-version",
            "VERSION_MISMATCH",
            "document_version_mismatch",
            False,
        ),
        (
            "document_hash",
            "0" * 64,
            "VERSION_MISMATCH",
            "document_hash_mismatch",
            False,
        ),
        (
            "document_id",
            "WRONG-ID",
            "DOCUMENT_NOT_FOUND",
            "document_id_mismatch",
            False,
        ),
        (
            "quote",
            "Қазақы",
            "QUOTE_MISMATCH",
            "quoted_text_differs_from_source",
            True,
        ),
    ],
    ids=["version-only", "hash-only", "id-only", "quote-only"],
)
def test_identity_and_quote_mutations(
    tmp_path: Path,
    field: str,
    value: str,
    status: str,
    reason: str,
    has_bounds: bool,
) -> None:
    payload = valid_payload()
    citation = payload["citation"]
    assert isinstance(citation, dict)
    citation[field] = value
    path = tmp_path / "mutated-external.json"
    write_payload(path, payload)
    result = run_cli("verify-external", str(DOCUMENT), str(path))
    assert result.returncode == 1
    assert result.stderr == ""
    output = json.loads(result.stdout)
    assert output["status"] == status
    assert output["reason_code"] == reason
    assert ("bounds" in output) is has_bounds


def test_wrong_hash_with_split_offset_reports_identity_failure(
    tmp_path: Path,
) -> None:
    payload = valid_payload()
    citation = payload["citation"]
    assert isinstance(citation, dict)
    citation.update(
        {
            "document_hash": "0" * 64,
            "unit": "utf8-byte",
            "start": 2,
            "end": 20,
        }
    )
    path = tmp_path / "wrong-hash-split-offset.json"
    write_payload(path, payload)
    result = run_cli("verify-external", str(DOCUMENT), str(path))
    assert result.returncode == 1
    assert result.stderr == ""
    output = json.loads(result.stdout)
    assert output["status"] == "VERSION_MISMATCH"
    assert output["reason_code"] == "document_hash_mismatch"
    assert "bounds" not in output


def test_matching_identity_with_split_offset_exits_two(tmp_path: Path) -> None:
    payload = valid_payload()
    citation = payload["citation"]
    assert isinstance(citation, dict)
    citation.update({"unit": "utf8-byte", "start": 2, "end": 20})
    path = tmp_path / "split-offset.json"
    write_payload(path, payload)
    result = run_cli("verify-external", str(DOCUMENT), str(path))
    assert result.returncode == 2
    assert result.stdout == ""
    assert "Traceback" not in result.stderr
    error = json.loads(result.stderr)
    assert error["kind"] == "tekmerion.cli_error"
    assert error["command"] == "verify-external"
    assert error["error_type"] == "RetrievalValidationError"


def test_sentinel_values_and_paths_never_leak_on_success_or_failure(
    tmp_path: Path,
) -> None:
    document_id = "EXT_DOC_ID_SENTINEL_81c4"
    version = "EXT_VERSION_SENTINEL_40d2"
    title = "EXT_TITLE_SENTINEL_5a9e"
    source_id = "EXT_SOURCE_ID_SENTINEL_b311"
    source_url = "https://EXT_SOURCE_URL_SENTINEL.example"
    quote = "EXT_QUOTE_SENTINEL_092f"
    text = "prefix " + quote + " suffix"
    doc = Document(
        document_id=document_id,
        version_id=version,
        text=text,
        title=title,
        source_id=source_id,
        source_url=source_url,
    )
    document_path = tmp_path / "EXT_DOCUMENT_PATH_SENTINEL.json"
    write_payload(
        document_path,
        {
            "schema_version": "1.0",
            "kind": "tekmerion.document",
            "document": document_to_payload(doc),
        },
    )
    start = len(b"prefix ")
    end = start + len(quote.encode("utf-8"))
    external_payload = {
        "schema_version": "1.0",
        "kind": "tekmerion.external_citation",
        "citation": {
            "document_id": document_id,
            "document_version": version,
            "document_hash": doc.content_hash,
            "quote": quote,
            "unit": "utf8-byte",
            "start": start,
            "end": end,
        },
    }
    external_path = tmp_path / "EXT_FILE_PATH_SENTINEL.json"
    write_payload(external_path, external_payload)
    success = run_cli(
        "verify-external",
        str(document_path),
        str(external_path),
    )
    assert success.returncode == 0, success.stderr
    combined = success.stdout + success.stderr
    sentinels = (
        document_id,
        version,
        title,
        source_id,
        source_url,
        quote,
        "EXT_DOCUMENT_PATH_SENTINEL",
        "EXT_FILE_PATH_SENTINEL",
    )
    for sentinel in sentinels:
        assert sentinel not in combined
    assert str(document_path) not in combined
    assert str(external_path) not in combined

    external_payload["citation"]["quote"] = "EXT_QUOTE_SENTINEL_OTHER"  # type: ignore[index]
    external_payload["citation"]["unit"] = "EXT_UNIT_SENTINEL"  # type: ignore[index]
    write_payload(external_path, external_payload)
    failure = run_cli(
        "verify-external",
        str(document_path),
        str(external_path),
    )
    assert failure.returncode == 2
    assert failure.stdout == ""
    combined = failure.stdout + failure.stderr
    for sentinel in (
        *sentinels,
        "EXT_QUOTE_SENTINEL_OTHER",
        "EXT_UNIT_SENTINEL",
    ):
        assert sentinel not in combined
    assert "Traceback" not in combined


def test_missing_document_and_external_files_have_safe_messages(
    tmp_path: Path,
) -> None:
    missing_document = tmp_path / "PRIVATE_DOC_PATH_SENTINEL.json"
    result = run_cli("verify-external", str(missing_document), str(EXTERNAL))
    assert result.returncode == 2
    assert result.stdout == ""
    error = json.loads(result.stderr)
    assert error["error_type"] == "RetrievalValidationError"
    assert error["message"] == ("document must be a readable Tekmerion document JSON file.")
    assert "PRIVATE_DOC_PATH_SENTINEL" not in result.stderr

    missing_external = tmp_path / "PRIVATE_EXTERNAL_PATH_SENTINEL.json"
    result = run_cli("verify-external", str(DOCUMENT), str(missing_external))
    assert result.returncode == 2
    assert result.stdout == ""
    error = json.loads(result.stderr)
    assert error["error_type"] == "RetrievalValidationError"
    assert error["message"] == EXTERNAL_ERROR
    assert "PRIVATE_EXTERNAL_PATH_SENTINEL" not in result.stderr


@pytest.mark.parametrize(
    "kind",
    [
        "missing-field",
        "null-field",
        "unknown-field",
        "duplicate-key",
        "invalid-utf8",
        "malformed-hash",
        "bool-offset",
        "wrong-schema",
    ],
)
def test_malformed_external_files_exit_two_without_sentinels(
    tmp_path: Path,
    kind: str,
) -> None:
    payload = valid_payload()
    citation = payload["citation"]
    assert isinstance(citation, dict)
    sentinel = "PRIVATE_EXTERNAL_" + kind.upper().replace("-", "_") + "_SENTINEL"
    path = tmp_path / (sentinel + ".json")
    if kind == "missing-field":
        citation.pop("quote")
        write_payload(path, payload)
    elif kind == "null-field":
        citation["document_version"] = None
        write_payload(path, payload)
    elif kind == "unknown-field":
        citation[sentinel] = "x"
        write_payload(path, payload)
    elif kind == "duplicate-key":
        path.write_text(
            '{"schema_version":"1.0","kind":"tekmerion.external_citation",'
            + '"citation":'
            + json.dumps(citation, ensure_ascii=False)
            + ',"citation":'
            + json.dumps(citation, ensure_ascii=False)
            + "}",
            encoding="utf-8",
        )
    elif kind == "invalid-utf8":
        path.write_bytes(b"\xff")
    elif kind == "malformed-hash":
        citation["document_hash"] = sentinel
        write_payload(path, payload)
    elif kind == "bool-offset":
        citation["start"] = True
        write_payload(path, payload)
    else:
        payload["schema_version"] = "2.0"
        payload[sentinel] = "x"
        write_payload(path, payload)
    result = run_cli("verify-external", str(DOCUMENT), str(path))
    assert result.returncode == 2
    assert result.stdout == ""
    assert "Traceback" not in result.stderr
    error = json.loads(result.stderr)
    assert error["kind"] == "tekmerion.cli_error"
    assert error["command"] == "verify-external"
    assert error["error_type"] == "RetrievalValidationError"
    assert error["message"] == EXTERNAL_ERROR
    assert sentinel not in result.stdout + result.stderr


def test_oversized_external_file_exits_two_safely(tmp_path: Path) -> None:
    sentinel = "PRIVATE_OVERSIZED_EXTERNAL_SENTINEL"
    path = tmp_path / (sentinel + ".json")
    path.write_bytes(b" " * (16 * 1024 * 1024 + 100))
    result = run_cli("verify-external", str(DOCUMENT), str(path))
    assert result.returncode == 2
    assert result.stdout == ""
    assert "Traceback" not in result.stderr
    error = json.loads(result.stderr)
    assert error["kind"] == "tekmerion.cli_error"
    assert error["command"] == "verify-external"
    assert error["error_type"] == "RetrievalValidationError"
    assert error["message"] == EXTERNAL_ERROR
    assert sentinel not in result.stdout + result.stderr


def test_help_lists_verify_external() -> None:
    result = run_cli("verify-external", "--help")
    assert result.returncode == 0
    assert "DOCUMENT" in result.stdout
    assert "EXTERNAL" in result.stdout
