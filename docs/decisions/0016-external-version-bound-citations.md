# ADR 0016: Verify external citations bound to a source identity

## Status

Accepted for TEK-016Y/Z.

## Context

`verify-span` checks a supplied span against the current local document and
therefore constructs local identity internally. External citations carry
their own document ID, version label, content hash, and literal quote. Those
fields must not be replaced with current-document metadata or a sliced quote,
and offsets must not be translated before source identity is checked.

## Decision

Add a strict versioned `tekmerion.external_citation` envelope:

```json
{
  "schema_version": "1.0",
  "kind": "tekmerion.external_citation",
  "citation": {
    "document_id": "required non-empty string",
    "document_version": "required non-empty string",
    "document_hash": "required 64-character hex SHA-256",
    "quote": "required non-empty string",
    "unit": "codepoint | utf8-byte | utf16-unit",
    "start": 0,
    "end": 1
  }
}
```

The envelope and citation objects are strict: missing or unknown fields,
wrong schema/kind, duplicate JSON keys, non-integer/boolean offsets, and
invalid hashes/units are rejected safely. Existing citation envelopes remain
unchanged. The loader uses bounded strict UTF-8 JSON parsing.

Add `load_external_citation_file`, `external_citation_from_payload`,
`verify_external_citation`, and the additive `verify-external` CLI. Structure
is validated first. For well-formed fields, source identity is checked in the
verifier's precedence order before offset conversion: wrong ID returns
`DOCUMENT_NOT_FOUND` (`document_id_mismatch`); wrong hash or version returns
`VERSION_MISMATCH` (`document_hash_mismatch` / `document_version_mismatch`).
Identity failure omits converted bounds and never calls conversion.

After identity agreement, `convert_offset_span` converts the explicit unit
without normalization or rounding; malformed/out-of-bounds/split boundaries
fail safely. A canonical `Citation` preserves the caller's document ID,
version, hash, and quote exactly and uses only verified converted code-point
bounds. Verification reuses `verify_citation`. No local metadata substitution,
query slicing, relocation, guessing, or semantic inference occurs.

Safe output includes only status, reason, offset unit, document content hash,
and three-unit bounds when conversion succeeded. CLI exits are 0 for exact
agreement, 1 for a well-formed source or quote mismatch, and 2 for invalid
input with empty stdout and one safe error. Both document and external file
loader failures use stable safe messages and never echo paths, fields, keys,
quotes, labels, or text.
