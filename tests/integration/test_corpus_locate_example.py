"""Integration checks for the synthetic corpus-locate example."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = PROJECT_ROOT / "examples" / "corpus_locate.py"


def load_example() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "corpus_locate_example",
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
        f"'corpus_locate_example', {str(EXAMPLE)!r})\n"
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


def test_example_prints_counts_truncation_and_writes_no_file(
    work_tmp: Path,
) -> None:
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
    assert "Synthetic corpus locate demonstration" in result.stdout
    assert "Limit 3: returned_count=3 truncated=True" in result.stdout
    assert "Limit 4: returned_count=4 truncated=True" in result.stdout
    assert "Limit 7: returned_count=7 truncated=False" in result.stdout
    assert "documents 0 and 2 have the same hash" in result.stdout
    assert "No file was written." in result.stdout
    assert "aaaa" not in result.stdout
    assert "baa" not in result.stdout
    assert list(work_tmp.iterdir()) == []


def test_example_results_match_corpus_helper() -> None:
    example = load_example()
    corpus = example.build_corpus()
    assert corpus.document_count == 3
    assert corpus.documents[0].content_hash == corpus.documents[2].content_hash
    three = example.locate_at(corpus, 3)
    four = example.locate_at(corpus, 4)
    seven = example.locate_at(corpus, 7)
    assert three.returned_count == 3 and three.truncated is True
    assert four.returned_count == 4 and four.truncated is True
    assert seven.returned_count == 7 and seven.truncated is False
    assert (
        four.hits[-1].document_ordinal,
        four.hits[-1].start,
        four.hits[-1].end,
    ) == (1, 1, 3)
    assert [hit.document_ordinal for hit in seven.hits] == [0, 0, 0, 1, 2, 2, 2]
