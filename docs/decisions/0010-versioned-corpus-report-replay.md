# ADR 0010: Versioned bounded-search reports and local replay

## Status

Accepted for TEK-016M/N.

## Context

A `locate_corpus` result is a bounded, ordered, already-safe record. Reproducing
it later requires a portable format that preserves the snapshot, limit,
truncation, and ordered hit fields without adding the query, passages, paths,
metadata, or timestamps. Replay must recompute results from local inputs rather
than trusting recorded statuses.

## Decision

Add a separate `tekmerion.corpus_report` JSON format, schema version `1.0`, with
algorithm identifier `tekmerion.locate_corpus` and algorithm version `1.0`. The
top-level fields are `schema_version`, `kind`, `algorithm`,
`algorithm_version`, `requested_limit`, `snapshot_id`, `offset_convention`,
`returned_count`, `truncated`, and ordered `hits`. Each hit uses only the
existing safe fields: `document_ordinal`, `document_content_hash`, `start`,
`end`, `status`, and `reason_code`. The format has a typed record and
deterministic UTF-8 serialization; `DocumentCorpus.to_dict()`, `locate_corpus`,
`locate-corpus`, and existing input formats are unchanged.

The parser reuses the shared bounded strict JSON reader. It rejects duplicate
or unknown keys, unsupported kind/version/algorithm values, malformed
hashes, boolean integers, invalid status/reason pairs, invalid ordinal/span
bounds, duplicate or out-of-order hits, and inconsistent
count/limit/truncation. The 16 MiB file cap and 1-through-1000 limit remain
enforced. The parser checks only structure; it does not treat a recorded status
as verification.

`tekmerion export-report` validates and serializes the report before creating
an exclusive new output file. It never overwrites an existing path and returns
a small safe summary. `tekmerion replay-report` is read-only: it loads the
report, local corpus, and caller-supplied query independently, recomputes the
corpus snapshot, reruns `locate_corpus` with the report's requested limit, and
compares all defined result fields including order, hashes, statuses, reasons,
and truncation. It also checks each reported hit's corpus membership, document
hash, span validity, query occurrence, and verifier status against the supplied
corpus. Export returns 0 after a successful exclusive write (report statuses
record any verification failures). Replay returns 0 only for an exact result
match with all reported hits verified; exit 1 means valid but differing results
or failed verification; exit 2 means invalid data or I/O with empty stdout and
one safe stderr error.

## Consequences

Replay establishes only that the supplied local corpus and query reproduce the
recorded bounded result. It cannot establish original query identity, prove
authorship or authenticity, recover omitted hits, or assess semantic support
or truth. Two different zero-hit queries can produce identical report bytes.
Hashes, counts, and offsets can still reveal information, so reports are for
local use. The format is not tamper-resistant, and snapshot equality remains
non-authenticating.
