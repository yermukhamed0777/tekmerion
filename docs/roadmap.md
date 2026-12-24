# Roadmap

Version 0.1.0.dev0 is the Phase 0 foundation. This roadmap records boundaries,
not commitments to add every listed feature. A narrow Phase 1 chunk-mapping and
exact literal retrieval increment is in progress and does not complete the
phase.

**Publication status:** the source is public on GitHub at
<https://github.com/yermukhamed0777/tekmerion> under the MIT license; see
[SECURITY.md](SECURITY.md) for the vulnerability reporting URL. These docs were
checked against commit `0994288` before this change. The GitHub Actions workflow
targets Ubuntu Python 3.10–3.14 plus a wheel build/install. This project is not
published to PyPI: PyPI `tekmerion` `0.2.0` is a different package
(`License: All rights reserved. (c) 2026 Axiovex Systems, LLC` in its wheel
`METADATA`). Do not run `pip install tekmerion` to install this project;
install from a GitHub source checkout. See [dependencies.md](dependencies.md).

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
offsets, exact single-document literal retrieval, bounded `locate` and
`locate-corpus` CLI workflows, a versioned corpus input file, explicit-file
corpus output (`build-corpus`), and versioned bounded corpus-report export and
replay (`export-report`, `replay-report`). General or ranked retrieval,
unbounded multi-document search, richer provenance, and further retrieval
evidence formats below remain open.

- Chunk documents with an explicit mapping to original offsets and version.
- General retrieval interfaces that supply documents and spans without bypassing
  deterministic verification; exact single-document literal candidates are now
  available separately.
- Richer provenance: retrieval timestamp, query, corpus snapshot, and source
  registry.
- Corpus output and export are implemented (`build-corpus` writes a new
  `tekmerion.corpus` file; `export-report` writes a new
  `tekmerion.corpus_report` file, replayed by `replay-report`); no general
  retrieval-evidence interchange format is planned here.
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
