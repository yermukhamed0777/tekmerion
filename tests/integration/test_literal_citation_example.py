"""Integration checks for the direct literal-retrieval example."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = PROJECT_ROOT / "examples" / "literal_citation_retrieval.py"
SOURCE_PREFIX = "Synthetic evidence note."
SOURCE_QUOTE = "steady evidence"


def run_example(cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(EXAMPLE)],
        cwd=cwd,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def test_importing_example_has_no_output_or_file_side_effects(
    work_tmp: Path,
) -> None:
    code = (
        "import importlib.util\n"
        "import sys\n"
        f"spec = importlib.util.spec_from_file_location("
        f"'literal_citation_retrieval_example', {str(EXAMPLE)!r})\n"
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


def test_example_reports_direct_and_chunk_results_without_source_text(
    work_tmp: Path,
) -> None:
    result = run_example(work_tmp)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    stdout = result.stdout

    assert "chunk raw mappings: 4" in stdout
    assert "chunk distinct occurrences: 2" in stdout
    assert "direct literal occurrences: 2" in stdout
    assert "chunk occurrence 1: start=37 end=52 status=EXACT_MATCH" in stdout
    assert "chunk occurrence 2: start=124 end=139 status=EXACT_MATCH" in stdout
    assert "direct occurrence 1: start=37 end=52 status=EXACT_MATCH" in stdout
    assert "direct occurrence 2: start=124 end=139 status=EXACT_MATCH" in stdout
    assert "cross-window chunk candidates: 0" in stdout
    assert "cross-window direct occurrences: 1" in stdout
    assert ("cross-window direct occurrence 1: start=20 end=80 status=EXACT_MATCH") in stdout
    assert "Source-text agreement only" in stdout or (
        "exact matching establishes source-text agreement only" in stdout
    )
    assert SOURCE_PREFIX not in stdout
    assert SOURCE_QUOTE not in stdout
    assert list(work_tmp.iterdir()) == []


def test_old_chunk_demo_still_reports_its_four_raw_mappings(
    work_tmp: Path,
) -> None:
    old_example = PROJECT_ROOT / "examples" / "chunked_citation.py"
    result = subprocess.run(
        [sys.executable, str(old_example)],
        cwd=work_tmp,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert result.returncode == 0, result.stderr
    assert "candidates before deduplication: 4" in result.stdout
    assert "boundary-spanning quote candidates: 0" in result.stdout
