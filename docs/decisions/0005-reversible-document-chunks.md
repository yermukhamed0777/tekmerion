# ADR 0005 — Reversible Document Chunks and Local-to-Absolute Mapping

- **Status:** Accepted for the Phase 1 increment
- **Date:** 2026-12-15
- **Scope:** deterministic document windows and citation-span mapping. General
  retrieval, JSON chunk schemas, vector databases, and semantic assessment are
  outside this decision.

## Context

Citations are defined against an original document version with zero-based
Unicode code-point offsets. Applications often split text into windows for
retrieval or review and then receive a citation relative to a window. Searching
for the quote in the original document is ambiguous when passages repeat and
can silently substitute one occurrence for another. A window may also become
stale when the document changes.

## Alternatives considered

1. Store only chunk text and find the first matching quote in the original
   document. This loses occurrence identity and can mis-map repeated text.
2. Use token or byte offsets and normalize text inside each chunk. This changes
   source identity and the established code-point offset convention.
3. Add a new chunk JSON schema or retrieval database first.
4. Define immutable chunk records with explicit document identity, full content
   hash, absolute code-point offsets, and a validated local-to-absolute map.

## Decision

### Chunk record

`DocumentChunk` is an immutable record containing:

- `chunk_id` — a deterministic identity derived from the canonical JSON of
  `document_id`, `version_id`, full 64-character `content_hash`, `start`, and
  `end`;
- `document_id`, `version_id`, and the full `content_hash`;
- absolute zero-based Unicode code-point offsets `[start, end)` into the
  original document;
- `text` — the exact original slice, with the same length as `end - start`.

The record does not embed a full `Document`, perform normalization, search for
a quote, or provide a new JSON representation. It stores only the slice it
represents. The full content hash and version remain available for freshness
and duplicate-identity comparisons.

`document_id` and `version_id` must be UTF-8-encodable strings. Isolated high or
low surrogates raise `ChunkValidationError` at chunk construction before an
identity is derived. The error does not echo the value or chunk text. Valid
multilingual identifiers are otherwise used unchanged and byte-for-byte in the
canonical identity.

Chunk IDs are stable across calls and processes because they are derived from
canonical metadata, not random values. A chunk's identity depends on its
document position and document version, not on the chunking parameter names.

### Windowing

`chunk_document(document, size, overlap)` returns a tuple of chunks.

- `size` must be an integer greater than zero.
- `overlap` must be an integer with `0 <= overlap < size`.
- Booleans are rejected as non-integers.
- The advance is `size - overlap`.
- The first window starts at zero. Each next window starts at the previous
  start plus the advance. The loop stops once a window reaches the end of the
  document.
- Empty documents produce no chunks.
- Every chunk is nonempty, its text is exactly `document.text[start:end]`, and
  no gap or redundant final window is produced.

With zero overlap, concatenating chunk texts reconstructs the original
document exactly. With overlap, the same original characters may appear in
multiple chunks, but their chunk IDs differ because their absolute spans differ.

### Mapping a local span

`map_chunk_span(document, chunk, local_start=..., local_end=..., quote=...)`
returns a `Citation` against the original document.

Before adding the chunk start, it validates:

1. the supplied document and chunk objects have the expected types;
2. the chunk's document ID, version ID, and full content hash match the
   supplied document;
3. the chunk's absolute bounds are valid for the original text and
   `document.text[chunk.start:chunk.end] == chunk.text`;
4. the local spans are integers, nonempty, and within the chunk's exact text.

It then returns a citation with absolute offsets:

```text
absolute_start = chunk.start + local_start
absolute_end   = chunk.start + local_end
```

The operation uses the original `document_version` label in the citation. A
stale or altered chunk record raises `ChunkValidationError`; no record is
silently updated.

The caller's `quote` is passed through unchanged. This mapping layer validates
span existence and chunk provenance; it does not replace a mismatching quote
with the source slice and does not certify that the quote matches the source.
`verify_citation` performs that check against the original document. A changed
quote therefore remains a changed quote and fails verification.

## Reasoning

- Explicit window coordinates remove the ambiguity of repeated passages.
- A content hash plus version label ties every chunk to one original version.
- Validating the chunk against the original before mapping prevents stale or
  tampered chunk records from manufacturing valid-looking absolute offsets.
- Keeping the quote unchanged preserves the deterministic verifier's ability to
  distinguish a bad quotation from a provenance failure.
- The design adds no dependency and no new interchange format.

## Consequences and limitations

- A quote that crosses chunk boundaries may be missed if no window contains
  the whole quote. Overlap reduces that risk but does not guarantee coverage
  for arbitrary quote lengths.
- The chunk API itself does not search chunks for occurrences, deduplicate
  citations, or implement general retrieval; an example can demonstrate those
  caller-side steps. A separate exact single-document literal iterator is
  recorded in ADR 0006 and does not change chunk mapping.
- Chunk records contain text slices and must be handled with the same data
  protection as the original document. No whole-document text is added to
  diagnostics or logs.
- `map_chunk_span` checks local bounds, not semantic support or factual truth.
- No JSON serialization decision is made here; adding one would require a
  separate versioned schema decision.
