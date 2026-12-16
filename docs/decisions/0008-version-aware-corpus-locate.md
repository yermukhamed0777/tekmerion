# ADR 0008 — Ordered Version-Aware Corpus and Bounded Locate

- **Status:** Accepted for the Phase 1 data increment
- **Date:** 2026-12-15
- **Scope:** an immutable in-memory corpus and a bounded multi-document literal
  locate helper. No filesystem crawling, fetching, ranking, semantic
  assessment, new retrieval algorithm, or on-disk corpus/JSON format is added.

## Document corpus

`DocumentCorpus` is an immutable ordered collection of existing `Document`
records. It accepts at most 128 documents and 16 MiB of aggregate UTF-8 source
text, validating incrementally. Unordered containers, wrong types, invalid
identity encoding, duplicate `(document_id, version_id)` pairs even with equal
hashes, and conflicting content for one pair are rejected. Different versions
of one ID, identical text under distinct IDs, empty documents, and an empty
corpus are valid. Caller lists are copied.

The snapshot ID is SHA-256 over a versioned canonical byte representation of
the ordered `(document_id, version_id, content_hash)` triples. The framing uses
an explicit version, document count, and length-prefixed UTF-8 fields, so
original Unicode is preserved and boundaries are unambiguous. Order matters;
document metadata such as title/source/timestamps, and source text itself, are
excluded. The snapshot identifies a search collection only; it is not
source-authenticity evidence and does not change document/chunk hashes.

Errors and safe record representations do not include raw text or identity
values. `to_dict()` exposes only snapshot version/ID, document count, and
aggregate text bytes.

## Bounded corpus locate

`locate_corpus(corpus, query, *, limit=100)` validates the corpus type, the
1-through-1000 strict integer limit, and the query even for an empty collection.
It uses `iter_literal_citations` lazily across documents in corpus order, then
ascending start within each document, preserving overlapping hits. It never
joins document text or deduplicates across versions.

At most `limit + 1` candidates are consumed globally, including across document
boundaries. Each returned candidate is verified with `verify_citation` against
its original document; real mismatch statuses/reason codes are retained. The
result reports the corpus snapshot ID, zero-based document ordinal, document
content hash, absolute document-local `[start, end)` code-point offsets,
verification status/reason, returned count, and truncated flag. It includes no
query, source passage, path, document identity, or free-text metadata. Hits from
identical content hashes remain distinct when their corpus ordinals differ.
No CLI or on-disk corpus format is added.

## Verification

Tests cover empty/bounded corpora, exact/over-limit counts and bytes, one-shot
inputs, mutation isolation, source-order and version/text snapshot changes,
fresh-process multilingual snapshot stability, duplicate/conflicting pairs,
safe errors/reprs/results, quote-splitting across documents, overlap ordering,
global consumption, empty/whitespace queries, Unicode/CRLF behavior, stale
versions, forced mismatches, and sentinel non-leakage. The example
`examples/corpus_locate.py` demonstrates the synthetic A v1, A v2, B v1
collection, limits 3/4/7, the expected 3 + 1 + 3 hits, and why equal content
hashes require ordinals to identify occurrences.
