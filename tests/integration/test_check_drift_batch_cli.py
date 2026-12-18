"""Subprocess tests for the `tekmerion check-drift-batch` command."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from tekmerion import Document, DocumentCorpus
from tekmerion.io.json_io import corpus_to_json

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = PROJECT_ROOT / "examples" / "fixtures"
CORPUS = FIXTURES / "corpus.json"
MIXED = FIXTURES / "citations_mixed.json"
ALL_VALID = FIXTURES / "citations_all_valid.json"
PAIRED = FIXTURES / "drift_batch_paired.json"
UNCHANGED = FIXTURES / "drift_batch_unchanged.json"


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


def test_mixed_fixture_audit_returns_moved_and_five_source_failures() -> None:
    result = run_cli(
        "check-drift-batch",
        str(CORPUS),
        str(MIXED),
        "--target-ordinal",
        "1",
    )
    assert result.returncode == 1
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["command"] == "check-drift-batch"
    assert payload["total"] == 6
    assert payload["counts"] == {
        "unchanged": 0,
        "moved": 1,
        "ambiguous": 0,
        "absent": 0,
        "source_failed": 5,
    }
    assert payload["all_unchanged"] is False
    assert payload["items"][0]["drift"] == "moved"
    assert payload["items"][0]["target_matches"] == [
        {
            "start": 1,
            "end": 3,
            "status": "EXACT_MATCH",
            "reason_code": "exact_source_match",
        }
    ]
    for item in payload["items"][1:]:
        assert item["source_verified"] is False
        assert item["drift"] is None
        assert item["target_matches"] == []


def test_paired_fixture_has_all_four_outcomes() -> None:
    result = run_cli(
        "check-drift-batch",
        str(CORPUS),
        str(PAIRED),
        "--target-ordinal",
        "1",
    )
    assert result.returncode == 1
    payload = json.loads(result.stdout)
    assert payload["counts"] == {
        "unchanged": 1,
        "moved": 1,
        "ambiguous": 1,
        "absent": 1,
        "source_failed": 0,
    }
    assert [item["drift"] for item in payload["items"]] == [
        "unchanged",
        "moved",
        "ambiguous",
        "absent",
    ]
    assert payload["items"][2]["ambiguous_lower_bound"] is True


def test_all_unchanged_fixture_exits_zero() -> None:
    result = run_cli(
        "check-drift-batch",
        str(CORPUS),
        str(UNCHANGED),
        "--target-ordinal",
        "1",
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["all_unchanged"] is True
    assert payload["total"] == 2
    assert payload["counts"] == {
        "unchanged": 2,
        "moved": 0,
        "ambiguous": 0,
        "absent": 0,
        "source_failed": 0,
    }


def test_mixed_sources_exit_two_with_empty_stdout() -> None:
    result = run_cli(
        "check-drift-batch",
        str(CORPUS),
        str(ALL_VALID),
        "--target-ordinal",
        "1",
    )
    assert result.returncode == 2
    assert result.stdout == ""
    assert "Traceback" not in result.stderr
    error = json.loads(result.stderr)
    assert error["kind"] == "tekmerion.cli_error"
    assert error["command"] == "check-drift-batch"


def test_wrong_target_stale_snapshot_and_bad_final_ordinal_exit_two(
    tmp_path: Path,
) -> None:
    payload = json.loads(PAIRED.read_text(encoding="utf-8"))
    stale = dict(payload)
    stale["snapshot_id"] = "0" * 64
    stale_path = tmp_path / "stale.json"
    stale_path.write_text(json.dumps(stale), encoding="utf-8")
    bad_final = json.loads(json.dumps(payload))
    bad_final["items"][-1]["document_ordinal"] = 99
    bad_final_path = tmp_path / "bad-final.json"
    bad_final_path.write_text(json.dumps(bad_final), encoding="utf-8")
    cases = [
        (PAIRED, "2"),
        (stale_path, "1"),
        (bad_final_path, "1"),
    ]
    for batch_path, target in cases:
        result = run_cli(
            "check-drift-batch",
            str(CORPUS),
            str(batch_path),
            "--target-ordinal",
            target,
        )
        assert result.returncode == 2
        assert result.stdout == ""
        error = json.loads(result.stderr)
        assert error["kind"] == "tekmerion.cli_error"
        assert error["command"] == "check-drift-batch"


def test_sentinel_values_never_appear_in_batch_drift_output(tmp_path: Path) -> None:
    document_id = "BATCH_DOCUMENT_ID_SENTINEL_f13a"
    version_source = "BATCH_VERSION_SOURCE_SENTINEL_6c22"
    version_target = "BATCH_VERSION_TARGET_SENTINEL_8d71"
    quote = "BATCH_QUOTE_SENTINEL_e392"
    citation_id = "BATCH_CITATION_ID_SENTINEL_71d0"
    title = "BATCH_TITLE_SENTINEL_8a54"
    source_id = "BATCH_SOURCE_ID_SENTINEL_0b7c"
    source_url = "https://BATCH_SOURCE_URL_SENTINEL.example"
    source = Document(
        document_id=document_id,
        version_id=version_source,
        text="prefix " + quote + " suffix",
        title=title,
        source_id=source_id,
        source_url=source_url,
    )
    target = Document(
        document_id=document_id,
        version_id=version_target,
        text="x prefix " + quote + " suffix",
    )
    corpus = DocumentCorpus((source, target))
    corpus_path = tmp_path / "BATCH_CORPUS_PATH_SENTINEL.json"
    corpus_path.write_text(corpus_to_json(corpus), encoding="utf-8")
    citation = {
        "document_id": document_id,
        "document_hash": source.content_hash,
        "document_version": version_source,
        "start": 7,
        "end": 7 + len(quote),
        "quote": quote,
        "citation_id": citation_id,
    }
    batch_path = tmp_path / "BATCH_PATH_SENTINEL.json"
    batch_path.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "kind": "tekmerion.citation_batch",
                "snapshot_id": corpus.snapshot_id,
                "items": [
                    {"document_ordinal": 0, "citation": citation},
                ],
            }
        ),
        encoding="utf-8",
    )
    result = run_cli(
        "check-drift-batch",
        str(corpus_path),
        str(batch_path),
        "--target-ordinal",
        "1",
    )
    assert result.returncode == 1, result.stderr
    combined = result.stdout + result.stderr
    for sentinel in (
        document_id,
        version_source,
        version_target,
        quote,
        citation_id,
        title,
        source_id,
        source_url,
        "BATCH_CORPUS_PATH_SENTINEL",
        "BATCH_PATH_SENTINEL",
    ):
        assert sentinel not in combined
    assert str(corpus_path) not in combined
    assert str(batch_path) not in combined


def test_help_lists_check_drift_batch() -> None:
    result = run_cli("check-drift-batch", "--help")
    assert result.returncode == 0
    assert "--target-ordinal" in result.stdout
