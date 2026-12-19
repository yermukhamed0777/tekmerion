# Verification Semantics

This document is the contract for what Tekmerion's deterministic verifier says
and does not say.

## 1. Distinct questions

The framework keeps these questions separate:

| Question | Phase 0 mechanism |
|---|---|
| Does the referenced document exist? | Document lookup; `DOCUMENT_NOT_FOUND` |
| Is it the correct version? | Expected content hash and optional version label; `VERSION_MISMATCH` |
| Do the offsets exist and form a valid non-empty span? | Code-point bounds checks; `INVALID_SPAN` |
| Does the quoted text match the source? | Exact slice comparison; `QUOTE_MISMATCH` |
| Is the passage relevant or supportive? | Explicit evidence relationship; not determined by the verifier |
| Does the passage actually support the claim? | Explicit relationship only; no semantic engine in Phase 0 |
| Should the system abstain? | Configurable `AbstentionPolicy` |

There is no combined truth score. A citation may be exact while an evidence
relationship is `NOT_EVALUATED`, `INSUFFICIENT`, or even `CONTRADICTS` (if the
quotation is of a passage that contradicts the claim). Exactness and support
are different properties.

## 2. Citation fields

Required fields:

| Field | Requirement |
|---|---|
| `document_id` | Non-empty string |
| `document_hash` | 64 hexadecimal characters (SHA-256) |
| `start` | Integer, not boolean |
| `end` | Integer, not boolean |
| `quote` | Non-empty string |

Optional fields:

| Field | Requirement |
|---|---|
| `citation_id` | Non-empty string if present |
| `document_version` | Non-empty string if present |

Unknown fields make the citation malformed. A `Citation` Python instance is not
validated in its constructor because it may represent untrusted input; passing
it to the verifier runs the same checks. A JSON object with malformed fields is
not an exception path for verification: it produces a structured result.

Requiring a non-empty quote prevents a zero-length citation from being reported
as an exact match. A non-empty quote with a zero-length span is
`INVALID_SPAN`.

## 3. Statuses and precedence

The verifier checks in this order:

1. **`MALFORMED_CITATION`** — the citation is not an object or violates the
   field rules above.
2. **`DOCUMENT_NOT_FOUND`** — no document was supplied, or the supplied document
   has a different `document_id`.
3. **`VERSION_MISMATCH`** — the expected content hash differs from the supplied
   document's computed hash, or the optional expected version label differs
   from the document's `version_id`.
4. **`INVALID_SPAN`** — offsets are negative, reversed, out of range, or
   zero-length. Negative, reversed, and out-of-range cases each have a stable
   reason code.
5. **`QUOTE_MISMATCH`** — the span is valid but `text[start:end] != quote`.
6. **`EXACT_MATCH`** — all prior checks passed and the slice equals the quote.

The order matters. A changed document is reported as a version mismatch even if
the old offsets would now point outside the text or into different content. A
malformed citation is reported as malformed even if the document is also
missing.

## 4. Exact-match guarantee

`EXACT_MATCH` means:

```text
supplied_document.document_id == citation.document_id
supplied_document.content_hash == citation.document_hash
optional version label matches, when supplied
0 <= citation.start < citation.end <= len(supplied_document.text)
supplied_document.text[citation.start:citation.end] == citation.quote
```

It does not mean:

- the source is authentic, trusted, or free of manipulation;
- the source is the newest version;
- the source actually exists at the claimed URL;
- the quote is representative of the whole passage;
- the passage is relevant to any particular claim;
- the passage supports or entails the claim;
- the claim is true;
- the system has performed any retrieval, semantic assessment, or fact-checking.

No semantic similarity score is exposed as a verification status because
similarity is not entailment.

## 5. Content identity

```text
content_hash = SHA-256(original_text encoded as UTF-8).hexdigest()
```

Hash computation uses the original Python string. No normalization, case
folding, whitespace collapsing, newline conversion, or BOM removal is applied to
the text. A file-level UTF-8 BOM is removed by the JSON reader before parsing;
a U+FEFF inside the text value remains part of the text.

The hash is not keyed or signed. If an attacker can replace both the document
and the expected hash in the citation, the hash check can still pass. A content
hash establishes integrity relative to an expected value, not authenticity.

## 6. Offsets and Unicode

Offsets are **zero-based Unicode code-point offsets with an exclusive end
boundary**. Python's `str` indexing matches this convention.

- A Cyrillic letter is one code point.
- A Kazakh letter such as `қ` is one code point.
- Many accented characters can be represented as a base character plus a
  combining mark (two code points in NFD) or one precomposed character (one code
  point in NFC).
- An emoji outside the Basic Multilingual Plane is one Python code point.

Therefore offsets are not UTF-8 byte offsets and not visual-glyph offsets. An
offset measured under one normalization form is not automatically valid under
the other. Tekmerion does not normalize source text after offsets are
established.

`normalization_info` and the `is_nfc`/`is_nfd` helpers are read-only
diagnostics. A caller that chooses to normalize must preserve the original
text, explicitly map offsets, and record that decision outside the deterministic
verifier.

## 7. Evidence relationships

Evidence labels are:

- `SUPPORTS`;
- `CONTRADICTS`;
- `INSUFFICIENT`;
- `NOT_EVALUATED` (default).

The verifier never assigns these. To assign any value other than
`NOT_EVALUATED`, the caller must provide a non-empty `relationship_source`.
The source label is descriptive; Tekmerion does not verify the human, model,
procedure, or annotation behind it. `NOT_EVALUATED` means no assessment has
been supplied; it does not mean the evidence is supportive or contradictory.

The presence of labels does not turn a claim into a fact. With semantic
assessment enabled, the policy can check whether labels exist and whether
support/contradiction counts meet thresholds. It cannot determine whether those
labels are correct.

## 8. Abstention policy

`AbstentionPolicy` controls whether a response may be produced. Defaults:

| Field | Default | Meaning |
|---|---|---|
| `require_citations` | true | At least one evidence item is required |
| `require_document_found` | true | Missing/mismatched documents cause abstention |
| `require_version_match` | true | Hash/version mismatches cause abstention |
| `require_exact_citations` | true | Every supplied citation must be exact |
| `require_semantic_assessment` | false | Semantic labels are not required unless enabled |
| `minimum_supporting_evidence` | 1 | Minimum `SUPPORTS` labels when semantic assessment is required |
| `maximum_contradicting_evidence` | 0 | Maximum `CONTRADICTS` labels when semantic assessment is required |

The requirements are cumulative prerequisites for an exact citation. If
`require_exact_citations` remains true while `require_document_found` or
`require_version_match` is disabled, a citation that fails an earlier check is
still not exact and causes abstention. A caller who deliberately wants a weaker
policy must disable the dependent exactness requirement as well.

Malformed citations always cause abstention when supplied because no
deterministic check can be completed. A malformed citation is not silently
treated as "no citation".

When semantic assessment is required:

- every supplied evidence item must have a relationship other than
  `NOT_EVALUATED`;
- the number of `SUPPORTS` items must meet the minimum;
- the number of `CONTRADICTS` items must not exceed the maximum;
- `INSUFFICIENT` does not count as support.

Abstention is a policy result. It is not a truth label and is not proof that the
claim is false. Likewise, a `RESPOND` decision under a citation-only policy is
not proof of factual accuracy.

## 9. Evaluation semantics

In evaluation, **acceptance** means the actual status is `EXACT_MATCH`.
Rejection means any other status.

| Metric | Definition |
|---|---|
| Exact-match successes (TP) | Expected accept and actual accept |
| Expected-rejection successes (TN) | Expected reject and actual reject |
| Unexpected acceptances (FP) | Expected reject but actual accept |
| Unexpected rejections (FN) | Expected accept but actual reject |
| Precision | TP / (TP + FP), or `null` when TP + FP = 0 |
| Recall | TP / (TP + FN), or `null` when TP + FN = 0 |

Status accuracy is reported separately because two different rejection statuses
can both be "expected reject" while only one is the correct diagnosis.
Per-category results use the same definitions.

The precision/recall names refer to classification against authored expected
labels, not to independent real-world ground truth. The synthetic benchmark
contains one strong example of an undefined denominator: a category containing
only expected rejections has no positive predictions and no positive labels, so
both precision and recall are `null`. Returning zero would falsely imply a
measured failure rate.

The benchmark is intended to detect implementation regressions. It is not a
sample from a population and has no confidence interval or generalisation
claim.

## 10. Chunk-local mapping and verification

`DocumentChunk` and `map_chunk_span` are mapping facilities, not additional
verification statuses. A chunk-local span is validated as a nonempty code-point
span within the exact chunk text before the validated chunk start is added.
Chunk construction also validates that its document and version identity
strings are UTF-8-encodable; invalid surrogates raise `ChunkValidationError`
before an identity is derived, without echoing the value or source text.

Before mapping, `map_chunk_span` requires the chunk to match the supplied
original document's ID, version label, and full content hash, and requires the
chunk bounds and text to equal the original slice. A stale or altered chunk
raises `ChunkValidationError`; it is never assigned a verifier status or
silently updated. The mapped citation retains the original document version
label and full content hash.

The caller's quote is passed through unchanged. Mapping does not compare it with
the chunk or original text and does not choose a source slice for it. The
citation must still be passed to `verify_citation`; only that verifier decides
`EXACT_MATCH`, `QUOTE_MISMATCH`, or another structured status. Consequently a
changed quote remains changed and fails with `QUOTE_MISMATCH`, while a chunk
record that is stale relative to a new document version is rejected before
verification.

Chunk mapping does not search chunks for occurrences or choose local bounds; a
separate exact single-document literal iterator is described in Section 11. A
quote that crosses chunk boundaries may be missed if no window contains it.
Exact matching still says nothing about support, relevance, or factual truth.

## 11. Exact single-document literal retrieval

`iter_literal_citations(document, quote)` scans the original document with
literal `str.find`, advancing one code point after each start so overlapping
occurrences survive. It yields candidates in ascending absolute start order and
carries the original document ID, version, hash, exclusive end, and caller
quote. It does not read chunks or materialize a candidate list.

Input validation happens before iteration. Invalid document or quote types,
empty quotes, and unencodable identity metadata or quotes raise
`RetrievalValidationError` without echoing values, text, or quotes.
Whitespace-only queries are valid and are not trimmed. Retrieval performs no
case folding, normalization, regex interpretation, fetching, ranking, source
logging, or semantic labelling. A zero-hit result is limited to the supplied
document and quote.

Retrieval proposes candidates only and assigns no verification status. Every
displayed candidate must still be passed to `verify_citation` against the
original document; only that verifier returns `EXACT_MATCH` or a rejection.

## 12. Bounded locate workflow

`locate_literal_citations(document, query, limit=100)` is an orchestration
helper over the exact literal iterator, not a new retrieval algorithm or
verifier status. `limit` is a strict integer from 1 through 1000; booleans,
floats, strings, and other values are rejected. The helper consumes at most
`limit + 1` candidates, verifies each selected candidate with
`verify_citation` against the supplied original document, and reports
`truncated` when that extra candidate exists. It does not claim a total count.

The result contains the original document content hash, the existing zero-based
exclusive-end offset convention, the returned count, `truncated`, and each
hit's `start`, `end`, `status`, and `reason_code`. It does not contain a raw
`Citation`, source text, query/quote, document ID, version, title, or source
metadata. If a candidate unexpectedly fails verification, that real status is
reported and the CLI exits 1 rather than hiding it. An empty result with no hits
is still a successful search, not evidence of absence.

The CLI reads the query from a bounded strict JSON file containing one string
value. That decoding preserves significant whitespace and escaped CRLF. Limits,
document/query file failures, invalid or surrogate values, and other invalid
data use safe field-specific errors with exit code 2 and empty stdout. The
command writes no files. Exact locating remains independent of semantic support,
factual truth, and document authenticity.

## 13. Ordered corpus snapshots and bounded multi-document locate

`DocumentCorpus` is an immutable ordered collection of at most 128 `Document`
records and 16 MiB of aggregate UTF-8 source text, validated incrementally.
Duplicate `(document_id, version_id)` pairs, conflicting content for one pair,
invalid identity encoding, wrong types, and unordered containers are rejected.
Different versions of one ID and equal text under distinct IDs are valid. The
snapshot ID is SHA-256 over a versioned length-prefixed canonical representation
of the ordered `(document_id, version_id, content_hash)` triples. It preserves
original Unicode and excludes source text and document metadata; it identifies
a collection snapshot, not source authenticity.

`locate_corpus(corpus, query, limit=100)` validates the corpus, strict
1-through-1000 limit, and query even for an empty corpus. It uses
`iter_literal_citations` lazily in corpus order and then ascending start within
each document. It never joins document text or deduplicates across versions.
At most `limit + 1` candidates are consumed globally, and every returned hit is
verified with `verify_citation` against its original document.

The result reports snapshot ID, zero-based document ordinal, document content
hash, document-local exclusive-end `[start, end)` offsets, status/reason,
returned count, and truncation. It omits query, passages, paths, document
identity labels, and free-text metadata. Equal content hashes with different
ordinals remain distinct; no total count, semantic support, factual truth, or
source authenticity is claimed.

## 14. Versioned corpus file and bounded corpus CLI

`tekmerion.corpus` is a single UTF-8 JSON object with ordered document payloads
and optional `expected_snapshot_id`. Documents are parsed with the existing
document reader, so supplied content hashes must match text. The ordered records
are passed through `DocumentCorpus`: duplicate identity pairs, conflicting
content, invalid identity encoding, and the 128-document/16 MiB aggregate-text
bounds remain enforced. The serialized file is separately capped at 16 MiB;
JSON overhead may make that cap bind earlier.

When present, `expected_snapshot_id` must be a 64-hex value equal to the
snapshot recomputed from the existing ordered `(document_id, version_id,
content_hash)` framing. Omission is allowed; explicit `null` is a present,
invalid value and is rejected. A mismatch rejects the input before searching.
Snapshot equality establishes only the defined ordered content identity, not
source authenticity.

`tekmerion locate-corpus` validates the strict 1-through-1000 limit (default
100), loads the query as a JSON string, and uses `locate_corpus`. It consumes at
most `limit + 1` candidates globally, verifies each reported hit against its
original document, and reports only the existing safe snapshot/ordinal/hash/
span/status fields. A valid zero-hit result exits 0; any reported verification
failure exits 1; invalid input exits 2 with empty stdout and one safe structured
stderr error. No query, passage, path, document/version label, arbitrary
metadata, unexpected key, or raw exception value is emitted.

## 15. Versioned corpus reports and local replay

`tekmerion.corpus_report` is a separate versioned representation of a bounded
`locate_corpus` result. It records the algorithm/version, requested limit,
snapshot ID, offset convention, returned count, truncation flag, and ordered
safe hit fields (`document_ordinal`, `document_content_hash`, `start`, `end`,
`status`, `reason_code`). It contains no query, query digest, passage, path,
metadata, identity label, timestamp, or raw text. Hashes, counts, and offsets
can still reveal information, so reports are intended for local use.

The strict structure parser checks only representation invariants: key
presence/duplication, version/kind/algorithm, hash syntax, non-boolean integer
types, status/reason compatibility, ordinal/span bounds, hit order/uniqueness,
and count/limit/truncation consistency. It does not accept a recorded status as
verification. Replay reads the local report, corpus, and caller-supplied query
independently, recomputes the snapshot, reruns the recorded limit, compares all
defined result fields in order, and verifies every reported hit's membership,
hash, span, query occurrence, and status. A replay match means only that the
supplied inputs reproduce the recorded bounded result. It cannot establish the
original query, authorship/authenticity, omitted hits, semantic support, or
factual truth; identical zero-hit reports can arise from different queries.

## 16. Supplied-citation batch verification

`tekmerion.citation_batch` is a separate versioned envelope with a required
exact `snapshot_id` and an ordered 1-through-1000-item list. Each item supplies
a zero-based `document_ordinal` and an existing untrusted citation payload.
Envelope structure, ordinal type/range, duplicate JSON keys, and batch bounds
are validated before processing. The citation payload itself is not repaired
or prevalidated: it is passed unchanged to the existing verifier, so malformed
citations become ordered `MALFORMED_CITATION` results rather than invalid
envelopes. Duplicate items are preserved.

A stale snapshot ID or an ordinal outside the supplied corpus is invalid input
and stops all item verification. For each accepted item, the document at the
recorded ordinal is the only document supplied to `verify_citation`. The batch
never searches for the quotation, relocates its offsets, guesses a version, or
fills a missing hash. Status/reason precedence remains the verifier's existing
precedence: malformed structure, document identity, content hash/version,
span validity, then exact quotation.

The result reports snapshot ID, total, counts for all existing verification
statuses, `all_exact`, and ordered index/ordinal/status/reason rows. It contains
no source text, quotation, identity label, metadata, path, or input value.
Counts are deterministic status counts, not semantic support or factual truth.

## 17. Local corpus import

`tekmerion build-corpus` imports explicitly selected local text files into the
existing versioned `tekmerion.corpus` input. Each entry supplies an explicit
`document_id`, `version_id`, and local path, and only those files are read, in
the order given. No directory recursion, glob expansion, URL fetching, PDF
extraction, or automatic metadata inference is performed; `title`, `language`,
`source_id`, `source_url`, `created_at`, and `retrieved_at` remain null, and
paths never become document metadata.

Entry count (1–128), duplicate `(document_id, version_id)` pairs, and UTF-8
encodability of identities are preflighted before reading. Distinct versions and
equal text under different identities are preserved. Each file is decoded as
strict UTF-8 from its exact bytes: CRLF, LF, tabs, whitespace, empty text,
combining marks, and a leading U+FEFF are preserved exactly. There is no
universal newline conversion, trimming, Unicode normalization, or replacement.
A leading UTF-8 BOM (`EF BB BF`) decodes to the code point `U+FEFF` at offset 0
rather than being removed: it is part of the text and its SHA-256 content hash,
and subsequent zero-based code-point offsets are shifted by one relative to the
same bytes without the BOM.

The aggregate source text is bounded by the existing 16 MiB UTF-8 source-text
limit, and the serialized corpus file is independently bounded to 16 MiB
including JSON structure and escaping overhead. Document payloads are produced
with `document_to_payload` (computed `content_hash`) in input order and the
envelope carries `expected_snapshot_id` equal to the recomputed corpus snapshot
ID. The serialized bytes are reloaded through the existing strict corpus loader
and must reproduce all texts, identities, hashes, order, and snapshot before
anything is written. Identical inputs produce identical serialized bytes
regardless of the input directories; changed text changes the content hash and
snapshot. Output requires an explicit new path and exclusive creation; an
existing path, including one of the input files, is rejected without modifying
it, and validation failures write nothing.

Inputs are opened with nonblocking flags where the platform provides them and
the opened handle must pass a regular-file check before reading, so FIFOs and
other special files cannot block the importer. Outputs are opened with exclusive
creation and the opened handle must also pass a regular-file check before any
write; existing files, special devices, and input collisions are rejected.

The corpus output intentionally contains the entire original text and document
identifiers. It is an input file, not a safe summary; `DocumentCorpus.to_dict()`
remains the bounded metadata-only summary. Terminal output contains neither
text nor identifiers nor paths, and import performs no semantic assessment,
version inference, or authenticity claim.

## 18. Citation offset drift between versions

`check_citation_drift(corpus, citation, *, source_ordinal, target_ordinal,
expected_snapshot_id)` requires an exact corpus snapshot and valid distinct
ordinals selecting documents with the same document ID and distinct version
labels. Equal text under distinct labels is valid. The citation payload is
passed unchanged to the existing verifier against the source document before
any target search. If source verification fails, its status and reason are
preserved, target search is skipped, and no drift outcome is assigned.

After exact source verification, only the target document is searched for the
original literal quote using the one-code-point-overlap retrieval iterator.
At most two target matches are consumed and each displayed match is verified
independently. A single match at the original source bounds is `unchanged`; a
single match elsewhere is `moved`; two matches are `ambiguous` with an explicit
lower-bound indicator even if the old span still matches; zero matches are
`absent`. Code points, CRLF, combining forms, and overlaps are preserved
without normalization. Results omit text, quotes, query digests, IDs, labels,
paths, metadata, and unexpected input values.

## 19. Batch citation drift against one target revision

`check_citation_drift_batch(corpus, batch, *, target_ordinal)` uses the existing
versioned `CitationBatch` snapshot as the expected snapshot and requires the
whole batch to preflight before any item is verified: 1–1000 items, one common
source ordinal, a valid distinct target ordinal, matching document ID, and
distinct source/target version labels. Mixed source ordinals are rejected for
this command; `verify-batch` continues to accept mixed sources.

Items are checked in order with unchanged citation payloads through
`check_citation_drift`. A failed source verification preserves its exact
status/reason, yields null drift, skips target search, and does not stop later
valid items. Target search retains the two-match bound and overlap behavior.
Counts for `unchanged`, `moved`, `ambiguous`, `absent`, and `source_failed`
sum to total. Results omit raw passages, quotes, citation IDs, identity labels,
paths, input values, and metadata. The CLI exits 0 only for all-verified
all-unchanged audits, 1 for completed drift/source failures, and 2 for invalid
input with empty stdout and one safe error.

## 20. Explicit offset units and span verification

`tekmerion.span_units` treats zero-based end-exclusive spans in code points,
UTF-8 bytes, or UTF-16 code units as explicit caller-supplied units. The unit is
never guessed. Conversion validates integer non-boolean offsets, rejects
negative, reversed, empty, out-of-bounds, and split-character boundaries, and
scans the original `Document.text` without adding a BOM, normalizing Unicode,
changing newlines, or stripping U+FEFF. Combining marks are separate code
points; UTF-16 surrogate pairs use two code units; grapheme-aware indexing is
not claimed.

The converted code-point bounds are passed with the unchanged supplied
literal query to the existing citation verifier against the current local
document. The safe result contains status, reason, canonical offset
convention, document content hash, and bounds in all three units. It never
derives the query from the document, relocates a mismatch, manufactures an
external citation identity, or assigns semantic support. Existing `verify`
remains the route for previously recorded version/hash claims. The CLI exits 0
for exact agreement, 1 for a structured mismatch at valid bounds, and 2 with
empty stdout and a safe stderr error for invalid conversion or input.

## 21. External citations bound to source identity

`tekmerion.external_citation` schema 1.0 is a separate strict envelope:
`{"schema_version":"1.0","kind":"tekmerion.external_citation","citation":{...}}`.
The citation object requires exactly `document_id`, `document_version`,
`document_hash`, `quote`, `unit`, `start`, and `end`. IDs and the version must
be non-empty strings; the quote must be a non-empty string; the hash must be
64 hex characters; unit is one of `codepoint`, `utf8-byte`, `utf16-unit`; and
offsets are non-boolean integers. Missing or unknown fields are rejected.

The loader and verification API preserve the caller's identity and quote
exactly. After structural validation, identity is checked in the existing
verifier precedence before offset conversion: a wrong document ID yields
`DOCUMENT_NOT_FOUND` / `document_id_mismatch`; a wrong content hash yields
`VERSION_MISMATCH` / `document_hash_mismatch`; a wrong version label yields
`VERSION_MISMATCH` / `document_version_mismatch`. Identity failures omit
converted bounds and do not call the converter. After identity agreement,
`convert_offset_span` performs explicit-unit conversion and rejects
split-character or malformed boundaries. The canonical citation uses the
caller's ID, version, hash, and quote with the converted code-point bounds and
reuses `verify_citation`.

The safe result contains status, reason, unit, document content hash, and
three-unit bounds only on successful conversion. `verify-span` remains the
separate supplied-span workflow against the current local document. The
`verify-external` CLI exits 0 for exact agreement, 1 for a well-formed identity
or quote mismatch, and 2 for invalid input with empty stdout and one safe JSON
error. Loader failures for both input files are wrapped in stable safe
messages; raw paths, keys, quotes, metadata, and exception text are not echoed.
