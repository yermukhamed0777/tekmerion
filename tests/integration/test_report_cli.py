"""Subprocess tests for Tekmerion report export and local replay."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from tekmerion import Document, DocumentCorpus
from tekmerion.io import (
    CORPUS_KIND,
    SCHEMA_VERSION,
    load_corpus_report_file,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CORPUS_FIXTURE = PROJECT_ROOT / "examples" / "fixtures" / "corpus.json"
QUERY_FIXTURE = PROJECT_ROOT / "examples" / "fixtures" / "corpus_query.json"


def run_cli(*args: str, cwd: Path = PROJECT_ROOT) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "tekmerion", *args],
        cwd=cwd,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def write_query(path: Path, query: str) -> None:
    path.write_text(json.dumps(query, ensure_ascii=False), encoding="utf-8")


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


def export_report(
    report: Path,
    *,
    corpus: Path = CORPUS_FIXTURE,
    query: Path = QUERY_FIXTURE,
    limit: int = 4,
) -> subprocess.CompletedProcess[str]:
    return run_cli(
        "export-report",
        str(corpus),
        "--query-file",
        str(query),
        "--limit",
        str(limit),
        "--output",
        str(report),
    )


def replay_report(
    report: Path,
    *,
    corpus: Path = CORPUS_FIXTURE,
    query: Path = QUERY_FIXTURE,
) -> subprocess.CompletedProcess[str]:
    return run_cli(
        "replay-report",
        str(report),
        str(corpus),
        "--query-file",
        str(query),
    )


def error_payload(
    result: subprocess.CompletedProcess[str],
    command: str,
) -> dict[str, Any]:
    assert result.returncode == 2
    assert result.stdout == ""
    assert "Traceback" not in result.stdout + result.stderr
    payload = json.loads(result.stderr)
    assert payload["kind"] == "tekmerion.cli_error"
    assert payload["command"] == command
    return payload


def test_help_lists_report_commands() -> None:
    top = run_cli("--help")
    assert top.returncode == 0
    assert "export-report" in top.stdout
    assert "replay-report" in top.stdout
    export_help = run_cli("export-report", "--help")
    assert export_help.returncode == 0
    assert "--output" in export_help.stdout
    replay_help = run_cli("replay-report", "--help")
    assert replay_help.returncode == 0
    assert "--query-file" in replay_help.stdout


def test_limit4_export_replay_and_read_only_inputs(work_tmp: Path) -> None:
    report_path = work_tmp / "report-limit4.json"
    second_path = work_tmp / "report-limit4-copy.json"
    exported = export_report(report_path)
    assert exported.returncode == 0, exported.stderr
    assert exported.stderr == ""
    summary = json.loads(exported.stdout)
    assert summary["command"] == "export-report"
    assert summary["report_kind"] == "tekmerion.corpus_report"
    assert summary["report_schema_version"] == "1.0"
    assert summary["algorithm"] == "tekmerion.locate_corpus"
    assert summary["algorithm_version"] == "1.0"
    assert summary["requested_limit"] == 4
    assert summary["returned_count"] == 4
    assert summary["truncated"] is True
    assert summary["all_exact"] is True
    report = load_corpus_report_file(report_path)
    assert report.requested_limit == 4
    assert report.returned_count == 4
    assert report.truncated is True
    assert report.hits[-1].document_ordinal == 1
    assert (report.hits[-1].start, report.hits[-1].end) == (1, 3)
    copied = export_report(second_path)
    assert copied.returncode == 0, copied.stderr
    assert report_path.read_bytes() == second_path.read_bytes()

    paths = (report_path, CORPUS_FIXTURE, QUERY_FIXTURE)
    before = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    replayed = replay_report(report_path)
    assert replayed.returncode == 0, replayed.stderr
    assert replayed.stderr == ""
    replay_payload = json.loads(replayed.stdout)
    assert replay_payload == {
        "schema_version": "1.0",
        "kind": "tekmerion.cli_result",
        "command": "replay-report",
        "matched": True,
        "snapshot_matched": True,
        "hits_verified": True,
        "differences": [],
    }
    after = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    assert before == after


@pytest.mark.parametrize(
    ("limit", "returned_count", "truncated"),
    [(3, 3, True), (4, 4, True), (7, 7, False)],
)
def test_report_limits_3_4_7(
    work_tmp: Path,
    limit: int,
    returned_count: int,
    truncated: bool,
) -> None:
    report_path = work_tmp / f"report-limit{limit}.json"
    exported = export_report(report_path, limit=limit)
    assert exported.returncode == 0, exported.stderr
    summary = json.loads(exported.stdout)
    assert summary["requested_limit"] == limit
    assert summary["returned_count"] == returned_count
    assert summary["truncated"] is truncated
    report = load_corpus_report_file(report_path)
    assert report.returned_count == returned_count
    assert report.truncated is truncated
    replayed = replay_report(report_path)
    assert replayed.returncode == 0, replayed.stderr
    assert json.loads(replayed.stdout)["matched"] is True


def test_altered_structurally_valid_span_fails_replay(work_tmp: Path) -> None:
    report_path = work_tmp / "report-span.json"
    assert export_report(report_path).returncode == 0
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    payload["hits"][-1]["start"] = 0
    payload["hits"][-1]["end"] = 1
    altered_path = work_tmp / "altered-span.json"
    altered_path.write_text(json.dumps(payload), encoding="utf-8")
    load_corpus_report_file(altered_path)
    replayed = replay_report(altered_path)
    assert replayed.returncode == 1, replayed.stderr
    assert replayed.stderr == ""
    response = json.loads(replayed.stdout)
    assert response["matched"] is False
    assert response["hits_verified"] is False
    assert any("span" in difference for difference in response["differences"])


def test_changed_corpus_with_new_snapshot_fails_replay(work_tmp: Path) -> None:
    report_path = work_tmp / "report-old-snapshot.json"
    assert export_report(report_path).returncode == 0
    changed = DocumentCorpus(
        (
            Document(document_id="A", text="aaaab", version_id="v1"),
            Document(document_id="A", text="baa", version_id="v2"),
            Document(document_id="B", text="aaaa", version_id="v1"),
        )
    )
    changed_path = work_tmp / "changed-corpus.json"
    write_corpus(changed_path, changed)
    replayed = replay_report(report_path, corpus=changed_path)
    assert replayed.returncode == 1, replayed.stderr
    assert replayed.stderr == ""
    response = json.loads(replayed.stdout)
    assert response["matched"] is False
    assert response["snapshot_matched"] is False


def test_different_query_yielding_different_hits_fails_replay(work_tmp: Path) -> None:
    report_path = work_tmp / "report-aa.json"
    assert export_report(report_path).returncode == 0
    other_query = work_tmp / "query-ba.json"
    write_query(other_query, "ba")
    replayed = replay_report(report_path, query=other_query)
    assert replayed.returncode == 1, replayed.stderr
    assert replayed.stderr == ""
    response = json.loads(replayed.stdout)
    assert response["matched"] is False
    assert "hits" in response["differences"] or any(
        difference.startswith("hits[") for difference in response["differences"]
    )


def test_forced_verifier_mismatch_export_then_normal_replay(work_tmp: Path) -> None:
    report_path = work_tmp / "forced-mismatch-report.json"
    helper = work_tmp / "forced_verifier_cli.py"
    helper.write_text(
        "\n".join(
            [
                "import sys",
                "import tekmerion.locate as locate_module",
                "from tekmerion import CitationVerificationResult, VerificationStatus",
                "def forced(document, citation):",
                "    return CitationVerificationResult(",
                "        status=VerificationStatus.QUOTE_MISMATCH,",
                "        reason_code='quoted_text_differs_from_source',",
                "        message='forced verifier mismatch',",
                "    )",
                "locate_module.verify_citation = forced",
                "from tekmerion.cli import main",
                "raise SystemExit(main(sys.argv[1:]))",
            ]
        ),
        encoding="utf-8",
    )
    exported = subprocess.run(
        [
            sys.executable,
            str(helper),
            "export-report",
            str(CORPUS_FIXTURE),
            "--query-file",
            str(QUERY_FIXTURE),
            "--limit",
            "4",
            "--output",
            str(report_path),
        ],
        cwd=PROJECT_ROOT,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert exported.returncode == 0, exported.stderr
    summary = json.loads(exported.stdout)
    assert summary["all_exact"] is False
    report = load_corpus_report_file(report_path)
    assert all(hit.status.value == "QUOTE_MISMATCH" for hit in report.hits)
    replayed = replay_report(report_path)
    assert replayed.returncode == 1, replayed.stderr
    assert replayed.stderr == ""
    response = json.loads(replayed.stdout)
    assert response["matched"] is False
    assert response["hits_verified"] is False
    assert any(difference.endswith(".status") for difference in response["differences"])


def test_malformed_report_exits_two_without_path_leak(work_tmp: Path) -> None:
    sentinel = "REPORT_PATH_SENTINEL"
    bad_report = work_tmp / f"bad-{sentinel}.json"
    bad_report.write_text("{not-json", encoding="utf-8")
    replayed = replay_report(bad_report)
    error = error_payload(replayed, "replay-report")
    assert error["error_type"] == "RetrievalValidationError"
    assert sentinel not in replayed.stdout + replayed.stderr


def test_output_collision_never_overwrites_existing_or_input(work_tmp: Path) -> None:
    sentinel = "OUTPUT_COLLISION_SENTINEL"
    existing = work_tmp / f"existing-{sentinel}.json"
    existing.write_text(sentinel, encoding="utf-8")
    exported = export_report(existing)
    error = error_payload(exported, "export-report")
    assert error["error_type"] == "RetrievalValidationError"
    assert sentinel not in exported.stdout + exported.stderr
    assert existing.read_text(encoding="utf-8") == sentinel

    corpus_before = CORPUS_FIXTURE.read_bytes()
    corpus_collision = export_report(CORPUS_FIXTURE)
    error = error_payload(corpus_collision, "export-report")
    assert error["error_type"] == "RetrievalValidationError"
    assert CORPUS_FIXTURE.read_bytes() == corpus_before


def test_export_and_replay_do_not_leak_sentinels(work_tmp: Path) -> None:
    path_sentinel = "SENTINEL_PATH_4c1f"
    query_sentinel = "SENTINEL_QUERY_4c1f"
    metadata_sentinel = "SENTINEL_METADATA_4c1f"
    corpus = DocumentCorpus(
        (
            Document(
                document_id=f"id-{metadata_sentinel}",
                text=f"context {query_sentinel} context",
                title=f"title-{metadata_sentinel}",
                source_id=f"source-{metadata_sentinel}",
                version_id="v1",
            ),
        )
    )
    corpus_path = work_tmp / f"corpus-{path_sentinel}.json"
    query_path = work_tmp / f"query-{path_sentinel}.json"
    report_path = work_tmp / f"report-{path_sentinel}.json"
    write_corpus(corpus_path, corpus)
    write_query(query_path, query_sentinel)
    exported = export_report(report_path, corpus=corpus_path, query=query_path)
    assert exported.returncode == 0, exported.stderr
    assert exported.stderr == ""
    report_text = report_path.read_text(encoding="utf-8")
    for sentinel in (path_sentinel, query_sentinel, metadata_sentinel):
        assert sentinel not in exported.stdout + exported.stderr
        assert sentinel not in report_text
    replayed = replay_report(report_path, corpus=corpus_path, query=query_path)
    assert replayed.returncode == 0, replayed.stderr
    assert replayed.stderr == ""
    for sentinel in (path_sentinel, query_sentinel, metadata_sentinel):
        assert sentinel not in replayed.stdout + replayed.stderr


def test_two_zero_hit_queries_produce_identical_report(work_tmp: Path) -> None:
    first_query = work_tmp / "zero-one.json"
    second_query = work_tmp / "zero-two.json"
    write_query(first_query, "no-such-query-one")
    write_query(second_query, "no-such-query-two")
    first_report = work_tmp / "zero-report-one.json"
    second_report = work_tmp / "zero-report-two.json"
    assert export_report(first_report, query=first_query).returncode == 0
    assert export_report(second_report, query=second_query).returncode == 0
    assert first_report.read_bytes() == second_report.read_bytes()
    report = load_corpus_report_file(first_report)
    assert report.returned_count == 0
    assert report.truncated is False
    for query_path, report_path in (
        (first_query, first_report),
        (second_query, first_report),
    ):
        replayed = replay_report(report_path, query=query_path)
        assert replayed.returncode == 0, replayed.stderr
        assert json.loads(replayed.stdout)["matched"] is True
