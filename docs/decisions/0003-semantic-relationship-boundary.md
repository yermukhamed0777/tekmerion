# ADR 0003 — Explicit Semantic Relationship Boundary

- **Status:** Accepted for Phase 0
- **Date:** 2026-12-15

## Context

A quotation may be exact but irrelevant, or exact and contradictory to a claim.
A semantic similarity score is not entailment. Provider-dependent models should
not become mandatory for the deterministic core.

## Alternatives considered

1. Add an LLM call inside citation verification to judge support.
2. Use a similarity score as a proxy for support.
3. Leave semantic support implicit and let applications infer it.
4. Model semantic relationships as explicit, supplied labels with no Phase 0
   semantic engine.

## Decision

`EvidenceRelationship` is one of `SUPPORTS`, `CONTRADICTS`, `INSUFFICIENT`, or
`NOT_EVALUATED`. The default is `NOT_EVALUATED`. Any other value requires a
non-empty `relationship_source` identifying the human, documented procedure, or
future adapter that supplied it.

The deterministic verifier never assigns these labels. The abstention policy can
require that labels exist and can count them, but it cannot validate their
truth.

## Reasoning

- It cleanly separates a testable text comparison from an interpretive judgment.
- It lets future local models, hosted models, human annotation, or formal
  procedures plug in without changing citation statuses.
- It avoids requiring credentials, network calls, or heavy AI frameworks for
  the core library.
- It makes the semantic layer's provenance visible.

## Consequences

- A claim-evidence system using Tekmerion must supply semantic labels through
  some external process before a policy requiring semantic assessment can
  produce a response.
- A policy that does not require semantic assessment checks citation integrity
  only; a response under that policy is not a factual endorsement.
- Future adapters need their own prompt-injection, data-leakage, evaluation,
  and provider-independence review.

## Limitations

Phase 0 provides no semantic model, no entailment benchmark, and no human
annotation interface. The non-empty source string is recorded metadata, not a
verified identity or signature.
