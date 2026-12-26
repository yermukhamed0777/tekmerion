"""Integration tests for the Tekmerion CLI."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tekmerion.cli import main

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BENCHMARK = PROJECT_ROOT / "datasets" / "synthetic" / "citation_benchmark.json"
WATER_DOCUMENT = PROJECT_ROOT / "examples" / "fixtures" / "water_document.json"
WATER_CITATION = PROJECT_ROOT / "examples" / "fixtures" / "water_citation.json"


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


def read_json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def test_help_and_version() -> None:
    help_result = run_cli("--help")
    assert help_result.returncode == 0
    assert "verify" in help_result.stdout
    assert "evaluate" in help_result.stdout
    version_result = run_cli("--version")
    assert version_result.returncode == 0
    assert "0.1.0.dev0" in version_result.stdout


def test_verify_example_is_exact() -> None:
    result = run_cli("verify", str(WATER_DOCUMENT), str(WATER_CITATION))
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["kind"] == "tekmerion.cli_result"
    assert payload["command"] == "verify"
    assert payload["result"]["status"] == "EXACT_MATCH"


def test_verify_quote_mismatch_exits_one(work_tmp: Path) -> None:
    envelope = read_json(WATER_CITATION)
    citation = envelope["citation"]
    assert isinstance(citation, dict)
    citation["quote"] = "water freezes at 0°"
    path = work_tmp / "mismatch.json"
    write_json(path, envelope)
    result = run_cli("verify", str(WATER_DOCUMENT), str(path))
    assert result.returncode == 1
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["result"]["status"] == "QUOTE_MISMATCH"
    assert payload["result"]["reason_code"] == "quoted_text_differs_from_source"


def test_verify_malformed_citation_payload_exits_one(work_tmp: Path) -> None:
    envelope = read_json(WATER_CITATION)
    citation = envelope["citation"]
    assert isinstance(citation, dict)
    del citation["document_hash"]
    path = work_tmp / "malformed.json"
    write_json(path, envelope)
    result = run_cli("verify", str(WATER_DOCUMENT), str(path))
    assert result.returncode == 1
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["result"]["status"] == "MALFORMED_CITATION"
    assert payload["result"]["reason_code"] == "missing_field"


def test_verify_missing_files_exit_two_with_structured_error() -> None:
    result = run_cli("verify", "missing-document.json", "missing-citation.json")
    assert result.returncode == 2
    assert result.stdout == ""
    payload = json.loads(result.stderr)
    assert payload["kind"] == "tekmerion.cli_error"
    assert payload["command"] == "verify"
    assert payload["error_type"] == "FileNotFoundError"


def test_evaluate_benchmark_is_clean() -> None:
    result = run_cli("evaluate", str(BENCHMARK))
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    report = payload["report"]
    assert payload["kind"] == "tekmerion.cli_result"
    assert report["kind"] == "tekmerion.evaluation_report"
    assert report["all_cases_as_expected"] is True
    overall = report["metrics"]["overall"]
    assert overall["total_cases"] == 24
    assert overall["exact_match_successes"] == 7
    assert overall["expected_rejection_successes"] == 17
    assert overall["unexpected_acceptances"] == 0
    assert overall["unexpected_rejections"] == 0
    assert overall["precision"] == 1.0
    assert overall["recall"] == 1.0


def test_evaluate_mismatched_expectation_exits_one(work_tmp: Path) -> None:
    payload = read_json(BENCHMARK)
    cases = payload["cases"]
    assert isinstance(cases, list)
    first = cases[0]
    assert isinstance(first, dict)
    first["expected_accept"] = False
    first["expected_status"] = "DOCUMENT_NOT_FOUND"
    path = work_tmp / "mismatched-benchmark.json"
    write_json(path, payload)
    result = run_cli("evaluate", str(path))
    assert result.returncode == 1
    report = json.loads(result.stdout)["report"]
    assert report["all_cases_as_expected"] is False
    assert report["metrics"]["overall"]["unexpected_acceptances"] == 1
    assert report["metrics"]["overall"]["status_mismatches"] == 1


def test_evaluate_invalid_dataset_exits_two(work_tmp: Path) -> None:
    path = work_tmp / "invalid-dataset.json"
    write_json(path, {"schema_version": "1.0"})
    result = run_cli("evaluate", str(path))
    assert result.returncode == 2
    assert result.stdout == ""
    payload = json.loads(result.stderr)
    assert payload["kind"] == "tekmerion.cli_error"
    assert payload["command"] == "evaluate"


def test_unknown_command_and_missing_argument() -> None:
    unknown = run_cli("not-a-command")
    assert unknown.returncode == 2
    assert "invalid choice" in unknown.stderr
    missing = run_cli("verify")
    assert missing.returncode == 2
    assert "required" in missing.stderr


def test_main_entrypoint_uses_current_streams(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["verify", str(WATER_DOCUMENT), str(WATER_CITATION)]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["result"]["status"] == "EXACT_MATCH"
    assert captured.err == ""

    assert main(["evaluate", str(BENCHMARK)]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["report"]["all_cases_as_expected"] is True

    assert main(["evaluate", "missing-dataset.json"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert json.loads(captured.err)["error_type"] == "FileNotFoundError"


def test_huge_integer_citation_does_not_crash_cli(work_tmp: Path) -> None:
    huge = "9" * 5000
    base = WATER_CITATION.read_text(encoding="utf-8")
    text = base.replace('"start": 0', f'"start": {huge}')
    assert text != base
    path = work_tmp / "huge-offset.json"
    path.write_text(text, encoding="utf-8")
    result = run_cli("verify", str(WATER_DOCUMENT), str(path))
    assert result.returncode in (1, 2)
    assert "Traceback" not in result.stdout + result.stderr
    if result.returncode == 2:
        payload = json.loads(result.stderr)
        assert payload["kind"] == "tekmerion.cli_error"
        assert result.stdout == ""
    else:
        payload = json.loads(result.stdout)
        assert payload["result"]["status"] == "INVALID_SPAN"
        assert result.stderr == ""


def test_huge_float_citation_error_payload_is_bounded(work_tmp: Path) -> None:
    token = "1e" + "9" * 99_998
    base = WATER_CITATION.read_text(encoding="utf-8")
    text = base.replace('"start": 0', f'"start": {token}')
    assert text != base
    path = work_tmp / "huge-float-offset.json"
    path.write_text(text, encoding="utf-8")
    result = run_cli("verify", str(WATER_DOCUMENT), str(path))
    assert result.returncode == 2
    assert result.stdout == ""
    assert len(result.stderr) <= 512
    assert "100000 characters total" in result.stderr
    payload = json.loads(result.stderr)
    assert payload["kind"] == "tekmerion.cli_error"
