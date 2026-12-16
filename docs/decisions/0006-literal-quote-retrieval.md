# ADR 0006 — Exact Literal Retrieval from One Original Document

- **Status:** Accepted for the Phase 1 increment
- **Date:** 2026-12-15
- **Scope:** exact literal quote candidates in one supplied `Document`. General
  retrieval, ranking, multi-document search, new JSON formats, and semantic
  assessment are outside this decision.

## Context

The chunk API maps fixed windows back to original offsets, but a quote that
crosses window boundaries may not appear in any chunk. A caller can search the
original document directly while still using the deterministic citation
verifier. A direct search must preserve overlapping occurrences and exact
Unicode behavior, must not materialize a chunk or occurrence list, and must not
replace a mismatching or unencodable quote.

## Proposed interface

```python
iter_literal_citations(document: Document, quote: str) -> Iterator[Citation]
```

The public function validates its arguments immediately and returns a lazy
iterator. It scans `document.text` directly with `str.find` and advances by one
code point after each start, so overlapping literal occurrences are yielded.
Each yielded `Citation` has:

- `document_id` from the supplied document;
- `document_version` from `document.version_id`;
- the full `document_hash` from `document.content_hash`;
- exact absolute zero-based code-point `start` and exclusive `end`;
- the caller's unchanged quote.

The function does not use chunk records, build a materialized chunk list or
candidate collection, trim, case-fold, normalize, repair, regex-interpret,
fetch, rank, log source passages, assign semantic labels, or add a schema.

## Domain and failure behavior

- `document` must be a `Document`; otherwise `RetrievalValidationError` is
  raised.
- `quote` must be a non-empty string. Whitespace-only quotes are valid and are
  not stripped. Non-string or empty quotes raise `RetrievalValidationError`.
- `document_id`, `version_id`, and `quote` must be UTF-8-encodable. Isolated
  high or low surrogates raise `RetrievalValidationError`; diagnostics do not
  echo the identity value, source text, or quote.
- An empty document or a quote longer than the document yields no results.
  No occurrence also yields no results; such a miss describes the supplied
  text only.
- No eager collection is built. Consuming only the first result of a repetitive
  input performs only the work needed to locate that result.

This error type is a retrieval-input validation error, not a citation
verification status. Retrieval only proposes candidates. Callers that display
results must pass each candidate to `verify_citation` against the original
document; only that verifier returns `EXACT_MATCH` or a rejection status.
Changing a candidate's quote, version, or hash is handled by the existing
verifier, not by retrieval.

## Consequences and limitations

- Direct retrieval avoids fixed-window misses for one original document and
  preserves overlapping occurrences without duplicate candidate collection.
- It is not general retrieval, ranking, multi-document search, a vector index,
  or a semantic assessment layer.
- Exact matching still establishes source-text agreement only; it says nothing
  about relevance, support, or factual truth.
- A zero-hit result is limited to the supplied document and quote and must not
  be generalized into a claim about other documents or sources.
