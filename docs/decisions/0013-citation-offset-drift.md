# ADR 0013: Citation offset drift between document versions

## Status

Accepted for TEK-016S/T.

## Context

A verified quotation may still occur at different offsets, multiple offsets,
or no offset in another version of the same document. Users need a bounded,
read-only comparison without rewriting the citation, silently choosing a
relocation, or treating a match as semantic support or source authenticity.

## Decision

Add `tekmerion.drift.check_citation_drift(corpus, citation, *, source_ordinal,
target_ordinal, expected_snapshot_id)` and the additive `check-drift` CLI. The
corpus must contain both versions, the supplied expected snapshot must exactly
match the corpus snapshot, and the source/target ordinals must be valid,
non-boolean, distinct integers. The selected documents must have the same
document ID and distinct version labels; equal text under different labels is
valid.

The original citation payload is passed unchanged to the existing verifier
against the selected source document before any target search. If source
verification fails, its status and reason are preserved, target matching is
skipped, and the result is a failed check with no drift outcome.

After an exact source verification, the target document alone is searched for
the original literal quote using the existing one-code-point-overlap retrieval
iterator. At most two target matches are consumed. Each displayed target
match is independently verified. A single match at the original source bounds
is `unchanged`; a single match elsewhere is `moved`; two or more matches are
`ambiguous` even when the old span still matches, with an explicit
lower-bound indicator; zero matches are `absent`. Exact code points, CRLF,
combining forms, and overlaps are preserved without normalization.

Results contain only snapshot, source/target ordinals, source status/reason,
the drift outcome, the ambiguous lower-bound flag, and at most two verified
target spans/status/reason. They omit raw text, quotes, query digests, document
IDs, labels, paths, metadata, and unexpected input values. The CLI exits 0 for
unchanged, 1 for moved/ambiguous/absent or failed source verification, and 2
for invalid input with one safe stderr error and empty stdout.

## Consequences

The check reports offset behavior for the supplied two versions only. It does
not rewrite citations, select a relocation automatically, infer missing
citation fields, assess semantic support or truth, establish source
authenticity, or provide a general diff engine.
