"""Synthetic ordered version-aware corpus locate demonstration.

The corpus contains three local synthetic document versions: A v1 with
"aaaa", A v2 with "baa", and B v1 with "aaaa". The example searches the
literal query "aa" at limits 3, 4, and 7. Source text, the query, and free-text
metadata are not printed; ordinals and content hashes keep equal-hash documents
distinct.

Run:
    python examples/corpus_locate.py

The example writes no file.
"""

from __future__ import annotations

from tekmerion import (
    CorpusLocateResult,
    Document,
    DocumentCorpus,
    locate_corpus,
)

DOCUMENT_LABELS = ("A v1", "A v2", "B v1")
QUERY = "aa"
LIMITS = (3, 4, 7)


def build_corpus() -> DocumentCorpus:
    """Return the ordered synthetic corpus used by the example."""
    return DocumentCorpus(
        (
            Document(document_id="A", version_id="v1", text="aaaa"),
            Document(document_id="A", version_id="v2", text="baa"),
            Document(document_id="B", version_id="v1", text="aaaa"),
        )
    )


def locate_at(corpus: DocumentCorpus, limit: int) -> CorpusLocateResult:
    """Run one bounded locate query for the example."""
    return locate_corpus(corpus, QUERY, limit=limit)


def _print_hits(result: CorpusLocateResult) -> None:
    for hit in result.hits:
        print(
            f"  ordinal={hit.document_ordinal} "
            f"hash={hit.document_content_hash[:12]}... "
            f"span=[{hit.start},{hit.end}) "
            f"status={hit.status.value} reason={hit.reason_code}"
        )


def main() -> int:
    """Print corpus counts, truncation, and occurrence identity evidence."""
    corpus = build_corpus()
    print("Synthetic corpus locate demonstration")
    print("Synthetic documents; source text, query, and metadata are not printed.")
    print(f"Snapshot: {corpus.snapshot_id}")
    print("Ordered documents (ordinal, label, content hash):")
    for ordinal, (label, document) in enumerate(
        zip(DOCUMENT_LABELS, corpus.documents, strict=True)
    ):
        print(f"  {ordinal} {label} {document.content_hash}")
    print()
    for limit in LIMITS:
        result = locate_at(corpus, limit)
        print(f"Limit {limit}: returned_count={result.returned_count} truncated={result.truncated}")
        _print_hits(result)
    print()
    print(
        "Equal content hashes cannot identify occurrences by themselves: "
        "documents 0 and 2 have the same hash but distinct ordinals. "
        "The corpus snapshot ID plus ordinal identifies the reported source."
    )
    print("No file was written.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
