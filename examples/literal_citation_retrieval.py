"""Demonstrate direct literal retrieval through the original document.

The example reuses the synthetic fixture from ``chunked_citation.py`` without
making production code import examples. It prints only counts, absolute bounds,
and deterministic statuses; it does not print source passages or quotes.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

from tekmerion import Citation, Document, chunk_document, iter_literal_citations, verify_citation


def load_fixture() -> ModuleType:
    """Load the sibling chunk-demo fixture as a test/example-only module."""
    fixture_path = Path(__file__).with_name("chunked_citation.py")
    spec = importlib.util.spec_from_file_location(
        "chunked_citation_fixture",
        fixture_path,
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load the chunk demonstration fixture.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def direct_occurrences(document: Document, quote: str) -> tuple[Citation, ...]:
    """Collect direct candidates for display only."""
    return tuple(iter_literal_citations(document, quote))


def _print_statuses(
    label: str,
    document: Document,
    citations: tuple[Citation, ...],
) -> None:
    for index, citation in enumerate(citations, start=1):
        result = verify_citation(document, citation)
        print(
            f"{label} {index}: start={citation.start} "
            f"end={citation.end} status={result.status.value}"
        )


def main() -> int:
    fixture = load_fixture()
    document = fixture.build_example_document()
    chunks = chunk_document(document, fixture.CHUNK_SIZE, fixture.OVERLAP)
    raw_mappings = fixture.find_literal_chunk_candidates(
        document,
        chunks,
        fixture.QUOTE,
    )
    chunk_occurrences = fixture.deduplicate_citations(raw_mappings)
    direct_occurrences_for_quote = direct_occurrences(document, fixture.QUOTE)

    print("Synthetic literal-retrieval comparison")
    print(f"chunk raw mappings: {len(raw_mappings)}")
    print(f"chunk distinct occurrences: {len(chunk_occurrences)}")
    print(f"direct literal occurrences: {len(direct_occurrences_for_quote)}")
    _print_statuses("chunk occurrence", document, chunk_occurrences)
    _print_statuses("direct occurrence", document, direct_occurrences_for_quote)

    crossing_quote = document.text[fixture.CROSS_WINDOW_START : fixture.CROSS_WINDOW_END]
    chunk_crossing = fixture.find_literal_chunk_candidates(
        document,
        chunks,
        crossing_quote,
    )
    direct_crossing = direct_occurrences(document, crossing_quote)
    print(f"cross-window chunk candidates: {len(chunk_crossing)}")
    print(f"cross-window direct occurrences: {len(direct_crossing)}")
    _print_statuses("cross-window direct occurrence", document, direct_crossing)

    print(
        "Note: exact matching establishes source-text agreement only; it does "
        "not establish semantic support or factual truth."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
