# ADR 0014: Batch citation drift audit against one target revision

## Status

Accepted for TEK-016U/V.

## Context

Users need to compare a supplied citation batch against one explicitly selected
target revision without creating a new input schema, silently choosing a
version, or changing the existing mixed-source `verify-batch` semantics.

## Decision

Add `tekmerion.drift.check_citation_drift_batch(corpus, batch, *,
target_ordinal)` and the additive `check-drift-batch` CLI. The existing
`CitationBatch` snapshot is the expected snapshot. The entire batch is
preflighted before any verification: 1–1000 valid items, one common source
ordinal, a valid distinct target ordinal, matching source/target document ID,
and distinct version labels. Mixed source ordinals are invalid input for this
new command only; `verify-batch` continues to support them.

Each unchanged supplied citation is checked against the common source and the
selected target through `check_citation_drift`. Source failure preserves its
exact status and reason, yields null drift, skips target search, and does not
stop later valid items. Literal target search keeps the existing at-most-two
match and overlap behavior. No quote, offset, or version is replaced
automatically.

Results contain safe per-item ordinals, source verification status/reason,
drift outcome/lower-bound flag, and at most two verified target spans.
Counts for `unchanged`, `moved`, `ambiguous`, `absent`, and `source_failed`
sum to total. Raw text, quotes, citation IDs, identity labels, paths, input
values, and metadata are omitted. The CLI exits 0 only when every item verifies
and is unchanged, 1 for a completed audit with drift/source failure, and 2 for
invalid input with one safe stderr error and empty stdout. No semantic support,
authenticity, or automatic relocation claim is made.
