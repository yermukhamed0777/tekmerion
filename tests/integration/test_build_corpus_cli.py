"""Subprocess tests for the `tekmerion build-corpus` importer command."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tekmerion.io import load_corpus_file

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = PROJECT_ROOT / "examples" / "fixtures"
QUERY_FIXTURE = FIXTURES / "corpus_query.json"
ALL_VALID_FIXTURE = FIXTURES / "citations_all_valid.json"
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


def write_inputs(root: Path, texts: tuple[bytes, bytes, bytes]) -> list[Path]:
    root.mkdir(parents=True, exist_ok=True)
    paths = []
    for index, data in enumerate(texts):
        path = root / f"source_{index}.txt"
        path.write_bytes(data)
        paths.append(path)
    return paths


def build_args(paths: list[Path], output: Path) -> tuple[str, ...]:
    return (
        "build-corpus",
        "--document",
        "A",
        "v1",
        str(paths[0]),
        "--document",
        "A",
        "v2",
        str(paths[1]),
        "--document",
        "B",
        "v1",
        str(paths[2]),
        "--output",
        str(output),
    )


def test_three_file_example_builds_corpus_usable_by_existing_commands(
    tmp_path: Path,
) -> None:
    paths = write_inputs(tmp_path / "inputs", (b"aaaa", b"baa", b"aaaa"))
    output = tmp_path / "built-corpus.json"
    built = run_cli(*build_args(paths, output))
    assert built.returncode == 0, built.stderr
    assert built.stderr == ""
    summary = json.loads(built.stdout)
    assert summary == {
        "schema_version": "1.0",
        "kind": "tekmerion.cli_result",
        "command": "build-corpus",
        "snapshot_id": EXPECTED_SNAPSHOT,
        "document_count": 3,
        "total_text_bytes": 11,
        "serialized_bytes": len(output.read_bytes()),
        "output_created": True,
    }
    corpus = load_corpus_file(output)
    assert corpus.snapshot_id == EXPECTED_SNAPSHOT
    assert [document.text for document in corpus.documents] == ["aaaa", "baa", "aaaa"]

    located = run_cli(
        "locate-corpus",
        str(output),
        "--query-file",
        str(QUERY_FIXTURE),
        "--limit",
        "4",
    )
    assert located.returncode == 0, located.stderr
    locate_payload = json.loads(located.stdout)
    assert locate_payload["snapshot_id"] == EXPECTED_SNAPSHOT
    assert locate_payload["returned_count"] == 4
    assert locate_payload["truncated"] is True
    assert [
        (hit["document_ordinal"], hit["start"], hit["end"]) for hit in locate_payload["hits"]
    ] == [
        (0, 0, 2),
        (0, 1, 3),
        (0, 2, 4),
        (1, 1, 3),
    ]

    verified = run_cli("verify-batch", str(output), str(ALL_VALID_FIXTURE))
    assert verified.returncode == 0, verified.stderr
    batch_payload = json.loads(verified.stdout)
    assert batch_payload["total"] == 3
    assert batch_payload["all_exact"] is True
    assert all(
        item["status"] == "EXACT_MATCH" and item["reason_code"] == "exact_source_match"
        for item in batch_payload["items"]
    )

    report = tmp_path / "report.json"
    exported = run_cli(
        "export-report",
        str(output),
        "--query-file",
        str(QUERY_FIXTURE),
        "--limit",
        "4",
        "--output",
        str(report),
    )
    assert exported.returncode == 0, exported.stderr
    replayed = run_cli(
        "replay-report",
        str(report),
        str(output),
        "--query-file",
        str(QUERY_FIXTURE),
    )
    assert replayed.returncode == 0, replayed.stderr
    replay_payload = json.loads(replayed.stdout)
    assert replay_payload["matched"] is True
    assert replay_payload["snapshot_matched"] is True
    assert replay_payload["hits_verified"] is True
    assert replay_payload["differences"] == []


def test_identical_bytes_from_different_input_directories(tmp_path: Path) -> None:
    first_paths = write_inputs(tmp_path / "one", (b"aaaa", b"baa", b"aaaa"))
    second_paths = write_inputs(tmp_path / "two", (b"aaaa", b"baa", b"aaaa"))
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    assert run_cli(*build_args(first_paths, first)).returncode == 0
    assert run_cli(*build_args(second_paths, second)).returncode == 0
    assert first.read_bytes() == second.read_bytes()


def test_changed_content_changes_snapshot_and_prior_batch_is_refused(
    tmp_path: Path,
) -> None:
    paths = write_inputs(tmp_path / "inputs", (b"aaaa", b"baa", b"aaaa"))
    output = tmp_path / "corpus.json"
    assert run_cli(*build_args(paths, output)).returncode == 0
    paths[2].write_bytes(b"aaab")
    changed = tmp_path / "changed.json"
    result = run_cli(*build_args(paths, changed))
    assert result.returncode == 0, result.stderr
    changed_summary = json.loads(result.stdout)
    assert changed_summary["snapshot_id"] != EXPECTED_SNAPSHOT
    assert output.read_bytes() != changed.read_bytes()
    refused = run_cli("verify-batch", str(changed), str(ALL_VALID_FIXTURE))
    assert refused.returncode == 2
    assert refused.stdout == ""
    error = json.loads(refused.stderr)
    assert error["error_type"] == "RetrievalValidationError"
    assert "snapshot" in error["message"]


def test_leading_bom_and_newlines_preserved_by_cli(tmp_path: Path) -> None:
    bom = b"\xef\xbb\xbfaaaa\r\nline\n"
    paths = write_inputs(tmp_path / "inputs", (bom, b"baa", b"aaaa"))
    output = tmp_path / "out.json"
    result = run_cli(*build_args(paths, output))
    assert result.returncode == 0, result.stderr
    corpus = load_corpus_file(output)
    first = corpus.documents[0]
    assert first.text == "\ufeffaaaa\r\nline\n"
    assert first.text.index("aa") == 1
    assert first.content_hash != corpus.documents[2].content_hash


def test_duplicate_identity_version_rejected_without_output(tmp_path: Path) -> None:
    path = tmp_path / "doc.txt"
    path.write_bytes(b"aaaa")
    output = tmp_path / "out.json"
    result = run_cli(
        "build-corpus",
        "--document",
        "A",
        "v1",
        str(path),
        "--document",
        "A",
        "v1",
        str(path),
        "--output",
        str(output),
    )
    assert result.returncode == 2
    assert result.stdout == ""
    error = json.loads(result.stderr)
    assert error["error_type"] == "RetrievalValidationError"
    assert "duplicate" in error["message"]
    assert not output.exists()


def test_invalid_utf8_missing_file_and_sentinel_privacy(tmp_path: Path) -> None:
    sentinel = "SENTINEL_SECRET_VALUE"
    bad = tmp_path / f"{sentinel}_name.txt"
    bad.write_bytes(b"ok\xff" + sentinel.encode("utf-8"))
    output = tmp_path / "out.json"
    result = run_cli(
        "build-corpus",
        "--document",
        f"ID_{sentinel}",
        "v1",
        str(bad),
        "--output",
        str(output),
    )
    assert result.returncode == 2
    assert result.stdout == ""
    combined = result.stdout + result.stderr
    assert sentinel not in combined
    assert str(tmp_path) not in combined
    assert json.loads(result.stderr)["error_type"] == "RetrievalValidationError"
    assert not output.exists()

    missing = tmp_path / f"{sentinel}_missing.txt"
    result = run_cli(
        "build-corpus",
        "--document",
        "A",
        "v1",
        str(missing),
        "--output",
        str(tmp_path / "other.json"),
    )
    assert result.returncode == 2
    assert result.stdout == ""
    assert sentinel not in result.stdout + result.stderr
    assert not (tmp_path / "other.json").exists()


def test_existing_output_and_input_collision_preserved(tmp_path: Path) -> None:
    paths = write_inputs(tmp_path / "inputs", (b"aaaa", b"baa", b"aaaa"))
    existing = tmp_path / "existing.json"
    existing.write_bytes(b"KEEP_ME")
    result = run_cli(*build_args(paths, existing))
    assert result.returncode == 2
    assert result.stdout == ""
    assert json.loads(result.stderr)["error_type"] == "RetrievalValidationError"
    assert "already exists" in json.loads(result.stderr)["message"]
    assert existing.read_bytes() == b"KEEP_ME"

    original = paths[0].read_bytes()
    collision = run_cli(
        "build-corpus",
        "--document",
        "A",
        "v1",
        str(paths[0]),
        "--output",
        str(paths[0]),
    )
    assert collision.returncode == 2
    assert paths[0].read_bytes() == original


def test_final_bad_input_leaves_no_output(tmp_path: Path) -> None:
    good = tmp_path / "good.txt"
    good.write_bytes(b"aaaa")
    bad = tmp_path / "bad.txt"
    bad.write_bytes(b"\xff\xfe")
    output = tmp_path / "never.json"
    result = run_cli(
        "build-corpus",
        "--document",
        "A",
        "v1",
        str(good),
        "--document",
        "B",
        "v1",
        str(bad),
        "--output",
        str(output),
    )
    assert result.returncode == 2
    assert result.stdout == ""
    assert not output.exists()


@pytest.mark.parametrize(
    "extra",
    [
        (),
        ("--document", "A", "v1"),
    ],
)
def test_usage_errors_exit_two(tmp_path: Path, extra: tuple[str, ...]) -> None:
    result = run_cli("build-corpus", *extra)
    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr.strip() != ""


def test_demo_script_writes_only_inside_fresh_scratch(tmp_path: Path) -> None:
    scratch = tmp_path / "fresh" / "demo"
    scratch.parent.mkdir()
    result = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "examples" / "build_corpus_demo.py"), str(scratch)],
        cwd=PROJECT_ROOT,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    summary = json.loads(result.stdout)
    assert summary == {
        "snapshot_id": EXPECTED_SNAPSHOT,
        "document_count": 3,
        "total_text_bytes": 11,
        "serialized_bytes": len((scratch / "corpus.json").read_bytes()),
        "reload_matched": True,
        "locate_returned_count": 4,
        "locate_truncated": True,
    }
    assert sorted(path.name for path in scratch.iterdir()) == [
        "corpus.json",
        "document_0.txt",
        "document_1.txt",
        "document_2.txt",
    ]
    assert (scratch / "document_0.txt").read_bytes() == b"aaaa"
    assert (scratch / "document_1.txt").read_bytes() == b"baa"
    assert (scratch / "document_2.txt").read_bytes() == b"aaaa"
    reuse = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "examples" / "build_corpus_demo.py"), str(scratch)],
        cwd=PROJECT_ROOT,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert reuse.returncode == 2
    assert reuse.stdout == ""
