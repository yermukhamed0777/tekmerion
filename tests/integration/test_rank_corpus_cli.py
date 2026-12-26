"""Subprocess, fixture and negative tests for the `rank-corpus` command."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tekmerion.corpus_import import write_corpus_file
from tekmerion.ranking import rank_metrics

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOCAL_SRC = PROJECT_ROOT / "src"

TEXTS = {
    "doc-en-0": "alpha beta gamma. alpha",
    "doc-en-1": "alpha alpha alpha delta.",
    "doc-kk-0": "Қазақ әдебиеті, Қазақстан.",
    "doc-ru-0": "Привет мир, привет.",
}


def make_corpus_file(tmp_path: Path) -> Path:
    sources: list[tuple[str, str, Path]] = []
    for document_id, text in TEXTS.items():
        path = tmp_path / f"{document_id}.txt"
        path.write_text(text, encoding="utf-8")
        sources.append((document_id, "v1", path))
    output = tmp_path / "corpus.json"
    write_corpus_file(sources, output)
    return output


def make_query_file(tmp_path: Path, query: str, name: str = "query.json") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(query, ensure_ascii=False), encoding="utf-8")
    return path


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(LOCAL_SRC)
    return subprocess.run(
        [sys.executable, "-m", "tekmerion", *args],
        cwd=PROJECT_ROOT,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )


def test_rank_corpus_returns_objective_expected_order(tmp_path: Path) -> None:
    corpus = make_corpus_file(tmp_path)
    query = make_query_file(tmp_path, "alpha")
    result = run_cli("rank-corpus", str(corpus), "--query-file", str(query))
    assert result.returncode == 0
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["kind"] == "tekmerion.cli_result"
    assert payload["command"] == "rank-corpus"
    assert payload["schema_version"] == "1.0"
    assert payload["result_schema_version"] == "1.2"
    assert payload["scoring"]["method"] == "bm25"
    assert [hit["ordinal"] for hit in payload["hits"]] == [1, 0]
    assert payload["hits"][0]["document_id"] == "doc-en-1"
    assert payload["hits"][0]["start"] == 0
    assert payload["hits"][0]["end"] == 5
    assert payload["hits"][0]["span"]["codepoint"] == [0, 5]
    assert payload["total_hits"] == 2
    assert payload["truncated"] is False


def test_rank_corpus_omitted_limit_truncates_at_ten(tmp_path: Path) -> None:
    sources = []
    for index in range(11):
        path = tmp_path / f"doc-{index}.txt"
        path.write_text(f"alpha {index}", encoding="utf-8")
        sources.append((path.stem, "v1", path))
    corpus = tmp_path / "corpus.json"
    write_corpus_file(sources, corpus)
    query = make_query_file(tmp_path, "alpha")
    result = run_cli("rank-corpus", str(corpus), "--query-file", str(query))
    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["limit"] == len(payload["hits"]) == 10
    assert payload["total_hits"] == 11
    assert payload["truncated"] is True


def test_rank_corpus_limit_provenance_and_determinism(tmp_path: Path) -> None:
    corpus = make_corpus_file(tmp_path)
    query = make_query_file(tmp_path, "привет")
    first = run_cli("rank-corpus", str(corpus), "--query-file", str(query), "--limit", "1")
    second = run_cli("rank-corpus", str(corpus), "--query-file", str(query), "--limit", "1")
    assert first.returncode == 0
    assert first.stdout == second.stdout
    payload = json.loads(first.stdout)
    assert payload["limit"] == 1
    assert payload["total_hits"] == 1
    assert payload["truncated"] is False
    assert [hit["ordinal"] for hit in payload["hits"]] == [3]
    assert len(payload["corpus_snapshot_id"]) == 64
    assert len(payload["query_sha256"]) == 64


def test_rank_corpus_multilingual_offsets(tmp_path: Path) -> None:
    corpus = make_corpus_file(tmp_path)
    query = make_query_file(tmp_path, "ҚАЗАҚ")
    result = run_cli("rank-corpus", str(corpus), "--query-file", str(query))
    assert result.returncode == 0
    hit = json.loads(result.stdout)["hits"][0]
    assert hit["document_id"] == "doc-kk-0"
    assert hit["span"] == {
        "codepoint": [0, 5],
        "utf8-byte": [0, 10],
        "utf16-unit": [0, 5],
    }


def test_rank_corpus_negative_inputs_have_empty_stdout(tmp_path: Path) -> None:
    corpus = make_corpus_file(tmp_path)
    query = make_query_file(tmp_path, "alpha")
    for args in (
        ("rank-corpus", str(tmp_path / "missing.json"), "--query-file", str(query)),
        ("rank-corpus", str(corpus), "--query-file", str(tmp_path / "missing-query.json")),
        ("rank-corpus", str(corpus), "--query-file", str(query), "--limit", "0"),
        ("rank-corpus", str(corpus), "--query-file", str(query), "--limit", "1001"),
        ("rank-corpus", str(corpus), "--query-file", str(query), "--limit", "abc"),
    ):
        result = run_cli(*args)
        assert result.returncode == 2, args
        assert result.stdout == "", args
        assert json.loads(result.stderr)["kind"] == "tekmerion.cli_error"

    no_tokens = make_query_file(tmp_path, "!!!", "no-tokens.json")
    result = run_cli("rank-corpus", str(corpus), "--query-file", str(no_tokens))
    assert result.returncode == 2
    assert result.stdout == ""


def test_help_and_prior_cli_commands_remain_available() -> None:
    result = run_cli("--help")
    assert result.returncode == 0
    for command in (
        "verify",
        "verify-span",
        "locate",
        "locate-corpus",
        "rank-corpus",
        "export-report",
        "build-corpus",
        "evaluate",
    ):
        assert command in result.stdout
    prior = run_cli(
        "verify",
        str(PROJECT_ROOT / "examples" / "fixtures" / "water_document.json"),
        str(PROJECT_ROOT / "examples" / "fixtures" / "water_citation.json"),
    )
    assert prior.returncode == 0
    assert json.loads(prior.stdout)["result"]["status"] == "EXACT_MATCH"


def test_objective_relevance_metrics_on_fixture_rankings() -> None:
    # Lexical ground truth: documents 1 and 0 contain "alpha".
    alpha_metrics = rank_metrics([1, 0, 2, 3], [1, 0], k=2)
    assert alpha_metrics["precision_at_k"] == 1.0
    assert alpha_metrics["recall_at_k"] == 1.0
    assert alpha_metrics["reciprocal_rank"] == 1.0
    partial = rank_metrics([3, 1, 0, 2], [1, 0], k=2)
    assert partial["precision_at_k"] == pytest.approx(0.5)
    assert partial["recall_at_k"] == pytest.approx(0.5)
    assert partial["reciprocal_rank"] == pytest.approx(0.5)
