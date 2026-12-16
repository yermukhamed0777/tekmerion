"""Map literal quote candidates from overlapping chunks back to the source.

This is an offline, caller-side workflow around the deterministic chunk and
citation APIs. It does not perform semantic assessment, call a model, fetch a
URL, or write a new JSON format. The source passages and quotes are not printed.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from tekmerion import (
    ChunkValidationError,
    Citation,
    Document,
    DocumentChunk,
    chunk_document,
    map_chunk_span,
    verify_citation,
)

EXAMPLE_TEXT = (
    "Synthetic evidence note. The phrase 'steady evidence' appears here. "
    "More field notes separate the two passages. "
    "The phrase 'steady evidence' appears again near the close. "
)
QUOTE = "steady evidence"
CHANGED_QUOTE = "steady evidencf"
CHUNK_SIZE = 72
OVERLAP = 36
CROSS_WINDOW_START = 20
CROSS_WINDOW_END = 80


def build_example_document() -> Document:
    """Return the synthetic document used by the example."""
    return Document(
        document_id="synthetic-chunk-demo",
        text=EXAMPLE_TEXT,
        title="Synthetic chunking example",
        language="en",
        version_id="v1",
    )


def find_literal_chunk_candidates(
    document: Document,
    chunks: Sequence[DocumentChunk],
    quote: str,
) -> tuple[Citation, ...]:
    """Find literal occurrences in chunks and map them to original offsets.

    Every occurrence is passed through :func:`map_chunk_span`. The same original
    occurrence can appear in several overlapping chunks; that duplication is
    left for :func:`deduplicate_citations` to remove. A quote that is not fully
    contained in a chunk is not found by this literal search.
    """
    if not isinstance(quote, str) or not quote:
        raise ValueError("quote must be a non-empty string.")

    found: list[Citation] = []
    for chunk in chunks:
        search_from = 0
        while True:
            local_start = chunk.text.find(quote, search_from)
            if local_start < 0:
                break
            local_end = local_start + len(quote)
            found.append(
                map_chunk_span(
                    document,
                    chunk,
                    local_start=local_start,
                    local_end=local_end,
                    quote=quote,
                )
            )
            search_from = local_start + 1
    return tuple(found)


def deduplicate_citations(citations: Iterable[Citation]) -> tuple[Citation, ...]:
    """Keep the first representation of each original occurrence.

    Identity here is document ID, document version, full content hash, and
    absolute bounds; overlapping chunks that contain the same source span are
    duplicates. Distinct absolute occurrences remain distinct.
    """
    seen: set[tuple[object, ...]] = set()
    unique: list[Citation] = []
    for citation in citations:
        identity = (
            citation.document_id,
            citation.document_version,
            citation.document_hash,
            citation.start,
            citation.end,
        )
        if identity in seen:
            continue
        seen.add(identity)
        unique.append(citation)
    return tuple(unique)


def main() -> int:
    """Run the demonstration and print only counts, offsets, and statuses."""
    document = build_example_document()
    chunks = chunk_document(document, CHUNK_SIZE, OVERLAP)
    candidates = find_literal_chunk_candidates(document, chunks, QUOTE)
    occurrences = deduplicate_citations(candidates)

    print(f"chunk size: {CHUNK_SIZE}, overlap: {OVERLAP}")
    print(f"chunks: {len(chunks)}")
    print(f"candidates before deduplication: {len(candidates)}")
    print(f"distinct occurrences: {len(occurrences)}")

    for index, citation in enumerate(occurrences, start=1):
        result = verify_citation(document, citation)
        print(
            f"occurrence {index}: start={citation.start} "
            f"end={citation.end} status={result.status.value} "
            f"reason={result.reason_code}"
        )

    first_chunk = chunks[0]
    local_start = first_chunk.text.index(QUOTE)
    local_end = local_start + len(QUOTE)
    changed_citation = map_chunk_span(
        document,
        first_chunk,
        local_start=local_start,
        local_end=local_end,
        quote=CHANGED_QUOTE,
    )
    changed_result = verify_citation(document, changed_citation)
    print(
        f"changed quote: status={changed_result.status.value} reason={changed_result.reason_code}"
    )

    stale_document = Document(
        document_id=document.document_id,
        text=document.text + " Revision.",
        version_id="v2",
    )
    stale_result = verify_citation(stale_document, occurrences[0])
    print(
        f"stale version citation: status={stale_result.status.value} "
        f"reason={stale_result.reason_code}"
    )
    try:
        map_chunk_span(
            stale_document,
            first_chunk,
            local_start=local_start,
            local_end=local_end,
            quote=QUOTE,
        )
    except ChunkValidationError:
        print("stale chunk mapping: rejected (ChunkValidationError)")
    else:
        raise AssertionError("stale chunk mapping unexpectedly succeeded")

    crossing_quote = document.text[CROSS_WINDOW_START:CROSS_WINDOW_END]
    crossing_candidates = find_literal_chunk_candidates(
        document,
        chunks,
        crossing_quote,
    )
    print(
        f"boundary-spanning quote candidates: {len(crossing_candidates)} "
        "(a quote not fully contained in any window is missed)"
    )
    print(
        "Note: exact matches describe source-text agreement only; no semantic "
        "support or factual truth is assigned."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
