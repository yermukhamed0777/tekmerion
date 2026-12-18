"""Subprocess tests for the `tekmerion check-drift` command."""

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
DRIFT_CITATION = FIXTURES / "drift_a_v1.json"
ALL_VALID = FIXTURES / "citations_all_valid.json"
SNAPSHOT = "a15bf6dd17e918dfe30493278b9fc3d3c30a62fe3d233ef59c29119b77a31fd3"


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


def write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def write_corpus(path: Path, documents: tuple[Document, ...]) -> DocumentCorpus:
    corpus = DocumentCorpus(documents)
    path.write_text(corpus_to_json(corpus), encoding="utf-8")
    return corpus


def citation_for(document: Document, *, start: int, end: int) -> dict[str, object]:
    return {
        "document_id": document.document_id,
        "document_hash": document.content_hash,
        "document_version": document.version_id,
        "start": start,
        "end": end,
        "quote": document.text[start:end],
        "citation_id": "fixture-citation",
    }


def write_citation(path: Path, citation: dict[str, object]) -> None:
    write_json(
        path,
        {
            "schema_version": "1.0",
            "kind": "tekmerion.citation",
            "citation": citation,
        },
    )


def test_forward_fixture_is_moved() -> None:
    result = run_cli(
        "check-drift",
        str(CORPUS),
        str(DRIFT_CITATION),
        "--source-ordinal",
        "0",
        "--target-ordinal",
        "1",
        "--expected-snapshot",
        SNAPSHOT,
    )
    assert result.returncode == 1
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["command"] == "check-drift"
    assert payload["source_status"] == "EXACT_MATCH"
    assert payload["source_verified"] is True
    assert payload["drift"] == "moved"
    assert payload["ambiguous_lower_bound"] is False
    assert payload["target_matches"] == [
        {
            "start": 1,
            "end": 3,
            "status": "EXACT_MATCH",
            "reason_code": "exact_source_match",
        }
    ]


def test_reverse_fixture_is_ambiguous_with_first_two_spans(tmp_path: Path) -> None:
    all_valid = json.loads(ALL_VALID.read_text(encoding="utf-8"))
    second = all_valid["items"][1]["citation"]
    citation = tmp_path / "second-citation.json"
    write_citation(citation, second)
    result = run_cli(
        "check-drift",
        str(CORPUS),
        str(citation),
        "--source-ordinal",
        "1",
        "--target-ordinal",
        "0",
        "--expected-snapshot",
        SNAPSHOT,
    )
    assert result.returncode == 1, result.stderr
    payload = json.loads(result.stdout)
    assert payload["source_verified"] is True
    assert payload["drift"] == "ambiguous"
    assert payload["ambiguous_lower_bound"] is True
    assert [(match["start"], match["end"]) for match in payload["target_matches"]] == [
        (0, 2),
        (1, 3),
    ]


def test_unchanged_requires_exactly_one_same_bounds_match(tmp_path: Path) -> None:
    source = Document(document_id="A", version_id="v1", text="aa")
    target = Document(document_id="A", version_id="v2", text="aa")
    corpus_path = tmp_path / "corpus.json"
    corpus = write_corpus(corpus_path, (source, target))
    citation_path = tmp_path / "citation.json"
    write_citation(citation_path, citation_for(source, start=0, end=2))
    result = run_cli(
        "check-drift",
        str(corpus_path),
        str(citation_path),
        "--source-ordinal",
        "0",
        "--target-ordinal",
        "1",
        "--expected-snapshot",
        corpus.snapshot_id,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["drift"] == "unchanged"
    assert payload["source_status"] == "EXACT_MATCH"
    assert [(match["start"], match["end"]) for match in payload["target_matches"]] == [(0, 2)]


def test_absent_target_exits_one(tmp_path: Path) -> None:
    source = Document(document_id="A", version_id="v1", text="aa")
    target = Document(document_id="A", version_id="v2", text="bb")
    corpus_path = tmp_path / "corpus.json"
    corpus = write_corpus(corpus_path, (source, target))
    citation_path = tmp_path / "citation.json"
    write_citation(citation_path, citation_for(source, start=0, end=2))
    result = run_cli(
        "check-drift",
        str(corpus_path),
        str(citation_path),
        "--source-ordinal",
        "0",
        "--target-ordinal",
        "1",
        "--expected-snapshot",
        corpus.snapshot_id,
    )
    assert result.returncode == 1, result.stderr
    payload = json.loads(result.stdout)
    assert payload["drift"] == "absent"
    assert payload["ambiguous_lower_bound"] is False
    assert payload["target_matches"] == []


def test_source_failure_exits_one_without_target_matches(tmp_path: Path) -> None:
    payload = json.loads(DRIFT_CITATION.read_text(encoding="utf-8"))
    payload["citation"]["quote"] = "bb"
    citation_path = tmp_path / "broken.json"
    write_json(citation_path, payload)
    result = run_cli(
        "check-drift",
        str(CORPUS),
        str(citation_path),
        "--source-ordinal",
        "0",
        "--target-ordinal",
        "1",
        "--expected-snapshot",
        SNAPSHOT,
    )
    assert result.returncode == 1, result.stderr
    payload = json.loads(result.stdout)
    assert payload["source_verified"] is False
    assert payload["source_status"] == "QUOTE_MISMATCH"
    assert payload["source_reason_code"] == "quoted_text_differs_from_source"
    assert payload["drift"] is None
    assert payload["target_matches"] == []


def test_stale_snapshot_and_wrong_identity_exit_two_with_empty_stdout() -> None:
    cases = [
        ("0" * 64, "0", "1"),
        (SNAPSHOT, "0", "2"),
        (SNAPSHOT, "0", "0"),
        (SNAPSHOT, "0", "not-an-ordinal"),
    ]
    for snapshot, source, target in cases:
        result = run_cli(
            "check-drift",
            str(CORPUS),
            str(DRIFT_CITATION),
            "--source-ordinal",
            source,
            "--target-ordinal",
            target,
            "--expected-snapshot",
            snapshot,
        )
        assert result.returncode == 2
        assert result.stdout == ""
        assert "Traceback" not in result.stderr
        error = json.loads(result.stderr)
        assert error["kind"] == "tekmerion.cli_error"
        assert error["command"] == "check-drift"


def test_sentinel_values_never_appear_in_output_or_diagnostics(tmp_path: Path) -> None:
    document_id = "DOCUMENT_ID_SENTINEL_2f90"
    version_source = "VERSION_SOURCE_SENTINEL_4a8e"
    version_target = "VERSION_TARGET_SENTINEL_9c1d"
    quote = "QUOTE_SENTINEL_7b42"
    citation_id = "CITATION_ID_SENTINEL_13e8"
    title = "TITLE_SENTINEL_51ac"
    source_id = "SOURCE_ID_SENTINEL_bd2a"
    source_url = "https://SOURCE_URL_SENTINEL.example"
    source = Document(
        document_id=document_id,
        version_id=version_source,
        text="before " + quote + " after",
        title=title,
        source_id=source_id,
        source_url=source_url,
    )
    target = Document(
        document_id=document_id,
        version_id=version_target,
        text="before " + quote + " after",
    )
    corpus_path = tmp_path / "CORPUS_PATH_SENTINEL.json"
    corpus = write_corpus(corpus_path, (source, target))
    citation = citation_for(source, start=7, end=7 + len(quote))
    citation["citation_id"] = citation_id
    citation_path = tmp_path / "CITATION_PATH_SENTINEL.json"
    write_citation(citation_path, citation)
    result = run_cli(
        "check-drift",
        str(corpus_path),
        str(citation_path),
        "--source-ordinal",
        "0",
        "--target-ordinal",
        "1",
        "--expected-snapshot",
        corpus.snapshot_id,
    )
    assert result.returncode == 0, result.stderr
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
        "CORPUS_PATH_SENTINEL",
        "CITATION_PATH_SENTINEL",
    ):
        assert sentinel not in combined
    assert str(corpus_path) not in combined
    assert str(citation_path) not in combined


def test_help_lists_check_drift() -> None:
    result = run_cli("check-drift", "--help")
    assert result.returncode == 0
    assert "--source-ordinal" in result.stdout
    assert "--target-ordinal" in result.stdout
    assert "--expected-snapshot" in result.stdout
