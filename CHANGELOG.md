# Changelog

## Publication status

The source is published on GitHub at
<https://github.com/yermukhamed0777/tekmerion> under the MIT license; see
[SECURITY.md](SECURITY.md) for the vulnerability reporting URL. These docs were
checked against commit `0994288` before this change. The GitHub Actions workflow
targets Ubuntu Python 3.10–3.14 plus a wheel build/install; its results are not
recorded in this tree.

This project is **not** published to PyPI. PyPI `tekmerion` `0.2.0` is a
different package whose wheel `METADATA` states
`License: All rights reserved. (c) 2026 Axiovex Systems, LLC` and has no
`Author:` line; the PyPI JSON `info.author` is `null`. Do not install this
project with `pip install tekmerion`; install from a GitHub source checkout.
The synthetic dataset in `datasets/synthetic/` is CC0-1.0
(`datasets/synthetic/LICENSE`); the code license remains MIT.

## [Unreleased] — Phase 1 chunk and retrieval increment (in progress)

This increment does not complete Phase 1. The current tree includes the
chunking and retrieval work listed below: `DocumentChunk`, `chunk_document`,
`map_chunk_span`, `iter_literal_citations`, bounded `locate`/`locate-corpus`,
explicit `build-corpus` output, and `export-report`/`replay-report`, together
with `verify-batch`, `check-drift`, `check-drift-batch`, `verify-span`, and
`verify-external` in `src/tekmerion/cli.py`.

### Added

- A separate strict `tekmerion.external_citation` schema 1.0 API and additive
  `verify-external` CLI. It binds caller-supplied document ID, version, hash,
  quote and unit/offset span, checks identity before conversion with the
  verifier's precedence and reason codes, reuses three-unit conversion and
  citation verification, and limits safe output to status/reason, unit, content
  hash and successful bounds. Both file loader failures are safely wrapped.
- Immutable `DocumentChunk` records for deterministic fixed-size windows with
  original document ID, version, full content hash, absolute code-point
  offsets, exact slice text, and stable chunk identities.
- `chunk_document` windowing with integer size/overlap validation, empty-document
  handling, zero-overlap exact reconstruction, and no gaps or redundant tails.
- `map_chunk_span` validation against the original document before mapping local
  spans to absolute citations, preserving the caller's quote for verification.
- An offline overlapping-window example that deduplicates literal candidates to
  distinct source occurrences and demonstrates exact, changed-quote, and
  stale-version outcomes without printing source passages.
- A separate exact single-document literal retrieval iterator with immediate
  input/UTF-8 validation, one-code-point overlap handling, lazy results, and
  unchanged citation verification semantics.
- An offline comparison example that retains the old chunk demo, recovers the
  cross-window `[20,80)` quote directly, and prints only counts, bounds, and
  statuses.
- A typed bounded `locate_literal_citations` helper, strict query-string loader,
  `locate` CLI command, and safe JSON result/error contract.
- The `water_query.json` fixture, which decodes to the exact quote in
  `water_citation.json`, plus locate tests for bounds, limits, truncation,
  Unicode/whitespace offsets, invalid input, and stream leakage.
- An immutable ordered `DocumentCorpus` with 128-document/16 MiB bounds,
  duplicate/version validation, safe summaries, and a versioned length-framed
  SHA-256 snapshot ID.
- A bounded `locate_corpus` helper that consumes candidates globally, preserves
  source/overlap order, verifies against the original documents, and reports
  snapshot ID, ordinal, content hash, local spans, and statuses without query or
  passage leakage.
- A synthetic corpus-locate example demonstrating 3 + 1 + 3 hits, truncation at
  limits 3/4/7, and equal-hash occurrences distinguished by ordinal.
- A strict `tekmerion.corpus` input reader with ordered document payloads,
  supplied content-hash checks, optional expected-snapshot validation, and the
  existing 128-document/16 MiB limits.
- A `locate-corpus` CLI command and synthetic corpus/query fixtures exposing the
  existing safe corpus result, global truncation limits, exit-1 verification
  failures, and privacy-preserving error handling.
- A strict `tekmerion.corpus_report` schema with deterministic UTF-8
  serialization, exclusive `export-report`, read-only `replay-report`,
  independent hit verification, and explicit exit 0/1/2 report/replay semantics.
- A versioned `tekmerion.citation_batch` envelope with exact snapshot gating,
  ordered supplied-citation verification, all-status counts, safe row output,
  and the additive `verify-batch` command with mixed/all-valid fixtures.
- An explicit local UTF-8 text importer and `build-corpus` command that preserve
  exact bytes, enforce corpus/JSON limits, validate regular inputs and outputs,
  write exclusively, and keep paths/text/identifiers out of terminal summaries.
- A typed citation offset-drift comparison and additive `check-drift` command
  that gate on the corpus snapshot and document identity, verify the source
  first, search only the target with the original literal quote, bound output
  to two verified spans, and report unchanged, moved, ambiguous, or absent.
- A typed batch drift audit and additive `check-drift-batch` command that
  preflight one common source ordinal plus an explicit target, preserve source
  failures separately from absent quotes, continue in input order, and report
  safe counts/items without changing mixed-source `verify-batch` behavior.

- A separate explicit-offset-unit adapter and additive `verify-span` command
  for zero-based code-point, UTF-8 byte, and UTF-16 spans, with split-character
  rejection, unchanged-query verification, and safe three-unit bounds.

### Fixed

- `verify-span` document/query file failures now cross the CLI boundary as
  stable safe `RetrievalValidationError` envelopes without leaking paths,
  unexpected fields, or duplicate keys; the detailed Python loaders retain
  their existing exception behavior.
- Chunk-local spans are validated before the chunk start is added; stale and
  altered chunk records raise `ChunkValidationError` instead of producing
  plausible-looking offsets.
- Chunk identity metadata is UTF-8-validated before identity hashing, so lone
  surrogates in `document_id` or `version_id` raise `ChunkValidationError`
  without echoing values or source text; valid multilingual IDs are unchanged.

### Scope

- No general or ranked retrieval, unbounded multi-document search, vector
  database, general filesystem crawler, semantic labels, or benchmark expansion
  is added. The query file is a single JSON string; corpus files are versioned
  inputs produced from explicitly selected local files or existing JSON, and
  search remains bounded, literal, and in-memory.

## [0.1.0.dev0] — 2026-12-15

Initial Phase 0 development foundation.

### Added

- Immutable `Document` with SHA-256 content hashing over original UTF-8 text.
- Read-only Unicode normalization diagnostics with no text rewriting.
- Zero-based Unicode code-point citation spans with an exclusive end.
- Deterministic `CitationVerifier` returning six structured statuses and
  explicit reason codes.
- Claim, evidence, evidence-relationship, and abstention-policy models.
- Structured abstention with configurable requirements, reason codes,
  explanations, and per-evidence verification results.
- Synthetic multilingual benchmark with 24 authored cases covering English,
  Russian, Kazakh, mixed-language punctuation, combining marks, repeated
  quotations, version mismatch, bad offsets, and malformed citations.
- Evaluation case/dataset/report models, guarded precision/recall, per-category
  metrics, and a deterministic runner.
- Versioned JSON readers for document, citation, and dataset files with strict
  field/key validation and a default 16 MiB file limit.
- Working `verify` and `evaluate` CLI commands, examples, tests, CI workflow,
  ADRs, and threat-model documentation.
- No runtime dependencies and no AI provider requirement.

### Limitations

- Semantic support and contradiction are labels supplied by a human or external
  process; no semantic assessment engine exists.
- Historical `0.1.0.dev0` limit: no retrieval, chunking, vector database, web
  backend, or authentication at that release. Chunking, exact literal retrieval,
  and bounded corpus/report workflows were added in the Unreleased section
  above; see `src/tekmerion/cli.py` for the current command set.
- Not independently validated on real-world citation accuracy.
- At the time of this initial release there was no publication channel; the
  source was later published on GitHub under MIT (see Publication status above).
  No PyPI release exists because PyPI `tekmerion` `0.2.0` is a different
  package; trademark availability has not been established.

### Fixed

- Integer literals beyond Python's configured decimal digit limit and overflow
  float literals such as `1e999` now produce structured serialization errors
  instead of escaping the CLI as tracebacks.
