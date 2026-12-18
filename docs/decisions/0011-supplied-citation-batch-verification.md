# ADR 0011: Supplied-citation batch verification

## Status

Accepted for TEK-016O/P.

## Context

Users need to audit quotations and offsets they already have, including
incorrect ones, against an ordered document corpus. The batch must use the
existing citation verifier without searching for a quote, moving offsets,
guessing a version, or filling missing hashes. A batch must also be tied to the
exact corpus snapshot before any item is processed.

## Decision

Add a distinct versioned envelope with kind `tekmerion.citation_batch`, schema
version `1.0`, an exact `snapshot_id`, and `items`. Each item contains an
explicit zero-based integer `document_ordinal` and an untrusted `citation`
payload that is passed unchanged to `CitationVerifier.verify`. Batches contain
1 through 1000 items; duplicate items are retained in order. The strict bounded
JSON reader rejects duplicate JSON keys, unknown/missing envelope fields,
boolean/non-integer ordinals, and structural bounds. A non-object or otherwise
malformed citation remains a `MALFORMED_CITATION` item, not an invalid
envelope.

`verify_citation_batch(corpus, batch)` requires a `DocumentCorpus` and typed
batch, checks the exact snapshot ID before any item is verified, and validates
all ordinals against the supplied corpus before processing. It then calls the
existing `verify_citation` for each item using the original document at that
ordinal. It never searches, relocates a quotation, guesses a version, or fills a
missing hash.

The result contains the snapshot ID, total, counts for every existing
verification status, `all_exact`, and ordered per-item index, ordinal, status,
and reason code. It never contains source text, quotations, identity labels,
paths, metadata, unexpected keys, or input values. Semantic support and truth
are never assessed.

The additive command is:

```powershell
python -m tekmerion verify-batch examples/fixtures/corpus.json examples/fixtures/citations_mixed.json
```

Exit 0 means all items are exact; exit 1 means the batch was validly processed
but contains failures; exit 2 means invalid envelope/data or I/O with empty
stdout and one safe stderr error.

## Consequences

The batch supports audit of supplied citations only. It cannot recover a
missing quote span, infer an intended version, or treat a malformed citation as
a processed verification result. Snapshot equality is not source
authenticity, and deterministic statuses are not factual or semantic truth.
