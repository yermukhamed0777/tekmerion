# ADR 0015: Explicit code-point, UTF-8 byte, and UTF-16 span units

## Status

Accepted for TEK-016W/X.

## Context

Callers may identify a quoted span using zero-based end-exclusive offsets in
Unicode code points, UTF-8 bytes, or UTF-16 code units. The deterministic core
uses code-point offsets and must not silently guess units, normalize text,
change newlines, strip a leading U+FEFF, or round a boundary into a character.

## Decision

Add the separate boundary adapter `tekmerion.span_units` with
`convert_offset_span(document, *, unit, start, end)`,
`verify_offset_span(document, query, *, unit, start, end)`, and the additive
`verify-span` CLI. Units are exactly `codepoint`, `utf8-byte`, and
`utf16-unit`. Conversion validates unit names and integer (non-boolean)
offsets, rejects negative, reversed, empty, out-of-bounds, and split-character
boundaries, and scans the original `Document.text` without adding an encoding
BOM. A literal U+FEFF is text; combining marks are separate code points; UTF-16
surrogate pairs count as two code units. No grapheme-aware indexing or Unicode
normalization is implied.

The verification result contains only status, reason, canonical code-point
offset convention, document content hash, and bounds in all three units.
Verification constructs a transient citation bound to the current local
document and passes the supplied literal query unchanged to the existing
verifier at the converted code-point span. It never derives the query from the
document, relocates a mismatch, manufactures an external citation identity, or
assigns semantic support. Existing `verify` remains the route for previously
recorded version/hash claims.

The CLI exits 0 for exact agreement, 1 for a structured mismatch at valid
bounds, and 2 with a safe stderr error and empty stdout for invalid conversion
or input. Output and diagnostics omit text, query, metadata, labels, and paths.
