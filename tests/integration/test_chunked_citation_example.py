"""Integration tests for the offline chunk-to-citation workflow."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from tekmerion import (
    ChunkValidationError,
    Document,
    VerificationStatus,
    chunk_document,
    map_chunk_span,
    verify_citation,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = PROJECT_ROOT / "examples" / "chunked_citation.py"


def load_example() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "chunked_citation_example",
        EXAMPLE,
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_importing_example_has_no_output_or_file_side_effects(
    work_tmp: Path,
) -> None:
    code = (
        "import importlib.util\n"
        "import sys\n"
        f"spec = importlib.util.spec_from_file_location("
        f"'chunked_citation_example', {str(EXAMPLE)!r})\n"
        "module = importlib.util.module_from_spec(spec)\n"
        "assert spec.loader is not None\n"
        "sys.modules[spec.name] = module\n"
        "spec.loader.exec_module(module)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=work_tmp,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert list(work_tmp.iterdir()) == []


def test_overlapping_chunk_candidates_deduplicate_to_distinct_occurrences() -> None:
    example = load_example()
    document = example.build_example_document()
    chunks = chunk_document(document, example.CHUNK_SIZE, example.OVERLAP)
    candidates = example.find_literal_chunk_candidates(
        document,
        chunks,
        example.QUOTE,
    )
    occurrences = example.deduplicate_citations(candidates)

    assert len(chunks) == 4
    assert len(candidates) == 4
    assert len({(citation.start, citation.end) for citation in candidates}) == 2
    assert len(occurrences) == 2
    expected_starts = [
        example.EXAMPLE_TEXT.index(example.QUOTE),
        example.EXAMPLE_TEXT.rindex(example.QUOTE),
    ]
    assert [citation.start for citation in occurrences] == expected_starts
    for citation in occurrences:
        assert citation.quote == example.QUOTE
        assert document.text[citation.start : citation.end] == example.QUOTE
        result = verify_citation(document, citation)
        assert result.status is VerificationStatus.EXACT_MATCH


def test_changed_quote_is_preserved_and_fails_verification() -> None:
    example = load_example()
    document = example.build_example_document()
    chunk = chunk_document(document, example.CHUNK_SIZE, example.OVERLAP)[0]
    local_start = chunk.text.index(example.QUOTE)
    local_end = local_start + len(example.QUOTE)
    citation = map_chunk_span(
        document,
        chunk,
        local_start=local_start,
        local_end=local_end,
        quote=example.CHANGED_QUOTE,
    )
    assert citation.quote == example.CHANGED_QUOTE
    assert citation.quote != document.text[citation.start : citation.end]
    result = verify_citation(document, citation)
    assert result.status is VerificationStatus.QUOTE_MISMATCH


def test_stale_version_cannot_verify_or_map() -> None:
    example = load_example()
    document = example.build_example_document()
    chunks = chunk_document(document, example.CHUNK_SIZE, example.OVERLAP)
    occurrence = example.find_literal_chunk_candidates(
        document,
        chunks,
        example.QUOTE,
    )[0]
    stale_document = Document(
        document_id=document.document_id,
        text=document.text + " Revision.",
        version_id="v2",
    )
    result = verify_citation(stale_document, occurrence)
    assert result.status is VerificationStatus.VERSION_MISMATCH

    chunk = chunks[0]
    local_start = chunk.text.index(example.QUOTE)
    local_end = local_start + len(example.QUOTE)
    with pytest.raises(ChunkValidationError):
        map_chunk_span(
            stale_document,
            chunk,
            local_start=local_start,
            local_end=local_end,
            quote=example.QUOTE,
        )


def test_cross_window_quote_is_documented_as_missed() -> None:
    example = load_example()
    document = example.build_example_document()
    chunks = chunk_document(document, example.CHUNK_SIZE, example.OVERLAP)
    crossing_quote = document.text[example.CROSS_WINDOW_START : example.CROSS_WINDOW_END]
    assert (
        example.find_literal_chunk_candidates(
            document,
            chunks,
            crossing_quote,
        )
        == ()
    )


def test_example_output_reports_counts_statuses_and_no_source_text(
    work_tmp: Path,
) -> None:
    example = load_example()
    result = subprocess.run(
        [sys.executable, str(EXAMPLE)],
        cwd=work_tmp,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert "chunks: 4" in result.stdout
    assert "candidates before deduplication: 4" in result.stdout
    assert "distinct occurrences: 2" in result.stdout
    assert (
        "occurrence 1: start=37 end=52 status=EXACT_MATCH reason=exact_source_match"
    ) in result.stdout
    assert (
        "occurrence 2: start=124 end=139 status=EXACT_MATCH reason=exact_source_match"
    ) in result.stdout
    assert "changed quote: status=QUOTE_MISMATCH" in result.stdout
    assert "stale version citation: status=VERSION_MISMATCH" in result.stdout
    assert "stale chunk mapping: rejected (ChunkValidationError)" in result.stdout
    assert "boundary-spanning quote candidates: 0" in result.stdout
    assert "no semantic support or factual truth is assigned" in result.stdout
    assert example.EXAMPLE_TEXT not in result.stdout
    assert example.QUOTE not in result.stdout
    assert example.CHANGED_QUOTE not in result.stdout
    assert "SUPPORTS" not in result.stdout
