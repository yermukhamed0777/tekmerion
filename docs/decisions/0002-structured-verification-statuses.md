# ADR 0002 — Structured Verification Statuses and Precedence

- **Status:** Accepted for Phase 0
- **Date:** 2026-12-15

## Context

AI systems often present a single "citation verified" score even though
document existence, version matching, offset validity, quote equality, semantic
support, and factual truth are different questions. Collapsing them makes it
impossible to explain what failed.

## Alternatives considered

1. Return a Boolean.
2. Return a numeric confidence or a weighted verification score.
3. Return separate deterministic statuses plus separately modeled semantic
   relationships.

## Decision

Return one of six explicit statuses with a stable reason code and structured
metadata: `EXACT_MATCH`, `DOCUMENT_NOT_FOUND`, `VERSION_MISMATCH`,
`INVALID_SPAN`, `QUOTE_MISMATCH`, or `MALFORMED_CITATION`.

Check in the order: structure, document identity, version/hash, span,
quotation, exact match. Semantic relationship labels are not returned by the
verifier.

## Reasoning

- A structured status tells an application what to repair or display.
- A confidence score would imply probabilistic semantics that this
  deterministic comparison does not have.
- A Boolean would conceal the difference between a missing document, a changed
  version, a bad span, and a misquotation.
- Checking version before text prevents a modified source from being described
  merely as a quote mismatch.

## Consequences

- Clients must handle several statuses rather than one boolean.
- A future model or provider cannot silently change status meanings.
- Evaluation can measure status accuracy separately from binary acceptance.

## Limitations

An exact match still does not establish factual truth or semantic support. The
status model does not include source authenticity, recency, or trust.
