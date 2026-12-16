# Roadmap

Version 0.1.0.dev0 is the Phase 0 foundation. This roadmap records boundaries,
not commitments to add every listed feature. A narrow Phase 1 chunk-mapping and
exact literal retrieval increment is in progress and does not complete the
phase.

## Phase 0 — Deterministic foundation (complete for `0.1.0.dev0`)

- Immutable document model and deterministic content hashing.
- Unicode code-point source spans and explicit offset convention.
- Structured deterministic citation verifier.
- Claim, evidence, relationship, and abstention models.
- Multilingual synthetic benchmark and reproducible evaluation runner.
- Versioned JSON, CLI, tests, and security documentation.
- Zero runtime dependencies and no provider requirement.

## Phase 1 — Chunking, retrieval, and richer provenance

**Current increment (in progress):** deterministic fixed-size immutable chunks
with stable IDs, validated mapping from chunk-local spans to original code-point
offsets, exact single-document literal retrieval, a bounded `locate` terminal
workflow, and bounded exact literal search over an ordered version-aware
in-memory corpus snapshot, plus a versioned corpus input file and
`locate-corpus` CLI. General or ranked retrieval, unbounded multi-document
search, corpus output/export formats, richer provenance, and stable export
formats below remain open.

- Chunk documents with an explicit mapping to original offsets and version.
- General retrieval interfaces that supply documents and spans without bypassing
  deterministic verification; exact single-document literal candidates are now
  available separately.
- Richer provenance: retrieval timestamp, query, corpus snapshot, and source
  registry.
- Stable export formats for retrieval evidence.
- No mandatory vector database or hosted backend.

## Phase 2 — Optional semantic assessment adapters

- Optional adapters for local or hosted models behind explicit interfaces.
- Separate result objects that keep semantic similarity distinct from
  entailment and from deterministic citation status.
- Record model/provider, prompt/version, and annotation source for each label.
- Prompt-injection isolation and data-handling review before any external text
  transmission.
- Human annotation workflows as a first-class alternative.

## Phase 3 — Multilingual benchmark expansion

- More English, Russian, and Kazakh cases.
- Human-annotated claim-evidence datasets with documented agreement.
- External or independently collected validation sets, with licenses.
- Language-specific offset, punctuation, and normalization test cases.
- Clear separation of synthetic fixtures, annotated sets, and independent
  benchmarks.

## Phase 4 — Integration with existing applications

Potential integration with ExplainBack, Synoptik, Aletheia, Scholion, Methodos,
CADET, and related projects must wait for ownership, licensing, and
architectural compatibility review. No code was copied from those applications
in Phase 0.

## Phase 5 — Developer infrastructure

- Adapters to evaluation libraries without making them mandatory.
- Developer dashboards for verification and abstention reports.
- Interoperability formats for evidence and annotation exchange.
- Community datasets, audits, and contributions.

## Cross-cutting rules

- Do not collapse deterministic statuses, semantic support, and factual truth
  into one score.
- Do not let semantic similarity be presented as proof.
- Do not require a provider API key for the deterministic core.
- Do not add a vector database, web backend, authentication system, or paid AI
  integration merely for architectural appearance.
- Do not fabricate benchmark data, citations, measurements, or independent
  results.
- Keep offset, hashing, and JSON/schema decisions versioned and documented.
