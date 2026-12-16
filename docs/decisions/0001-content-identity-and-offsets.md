# ADR 0001 — Content Identity and Offset Convention

- **Status:** Accepted for Phase 0
- **Date:** 2026-12-15

## Context

A citation is only meaningful relative to a specific source version and a
specific text position. Byte offsets, code-point offsets, and inclusive end
boundaries differ, especially for Cyrillic, Kazakh, combining characters, and
emoji. Unicode normalization can change string length and content hashes.

## Alternatives considered

1. Use UTF-8 byte offsets with an inclusive end.
2. Normalize all text to NFC and hide the change from callers.
3. Use a library-specific offset object with no simple arithmetic.
4. Use zero-based Unicode code points with an exclusive end and no implicit
   normalization.

## Decision

- Store the original document text unchanged.
- Compute `SHA-256` over the UTF-8 bytes of that original text.
- Use zero-based Unicode code-point offsets with an exclusive end.
- Validate non-empty spans satisfying
  `0 <= start < end <= len(text)`.
- Reject loaded document records whose supplied content hash does not match
  their text instead of silently recomputing.
- Provide read-only NFC/NFD diagnostics but no automatic normalization.

## Reasoning

- Python string indexing and slicing use Unicode code points, so the Python API
  and the stored offset convention agree without conversion.
- An exclusive end matches slicing and avoids off-by-one ambiguity.
- Silent normalization would invalidate offsets and content hashes and obscure a
  data transformation.
- Hash mismatch on load is a useful integrity signal; recomputing it would hide
  modification of the record.

## Consequences

- Callers that use byte or grapheme-cluster offsets must convert them before
  constructing a citation.
- Callers that need normalized comparisons must perform normalization as an
  explicit upstream step, preserve the original text, and map offsets.
- Empty quotations are rejected as malformed; zero-length spans are invalid.
- Hashes are content-integrity values, not signatures or authenticity proofs.

## Limitations

The model does not detect visually similar homoglyphs, bidi controls, or
spoofing. It does not timestamp or authenticate a version.
