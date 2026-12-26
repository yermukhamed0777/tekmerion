# ADR 0017 — Bounded deterministic lexical ranking

**Status:** accepted for the bounded Phase 1 increment TEK-024
**Date:** 2026-12-21
**Amended by:** ADR 0018 (span selection only — the earliest-token rule below is
superseded by best-passage selection; scores, ordering, tokenization, bounds and
all other guarantees here are unchanged)

## Context

Tekmerion has exact literal retrieval and bounded `locate-corpus` over an
immutable ordered corpus, but no ranked retrieval. Phase 1 needs a local,
deterministic lexical backend that can propose candidate document spans without
turning into a semantic support engine or requiring a hosted service or vector
database.

## Decision

Add `tekmerion.ranking` with an explicit BM25-style scorer:

- Parameters `k1 = 1.5`, `b = 0.75`, positive smoothed IDF
  `log(1 + (N - df + 0.5)/(df + 0.5))`.
- Tokenization is Unicode `\\w+` with `str.casefold()` only: no Unicode
  normalization, stemming, translation, or case folding repair. Original
  code-point offsets from `re.finditer` are preserved.
- One representative hit per document (the earliest matching token) keeps
  document ranking unambiguous. Every hit reports `document_id`, `version_id`,
  `content_hash`, corpus ordinal, code-point `start`/`end`, and the same span in
  `utf8-byte` and `utf16-unit` units. No source passage or quote is echoed.
- Scores are compared at 12 decimal places; ties are broken by corpus ordinal,
  then start, then end. Results are stable for identical inputs.
- `limit` is an integer from 1 to 1000 (default 10), validated before any
  computation; `total_hits` and `truncated` are always reported.
- `RankedSearchResult` carries `corpus_snapshot_id` (from the existing
  `DocumentCorpus` snapshot) and `query_sha256` (SHA-256 of the exact UTF-8
  query string). Output JSON is versioned (`1.0`) and stable.
- `rank_metrics(retrieved, relevant, k)` reports precision@k, recall@k and
  reciprocal rank over ordinal identifiers. Relevance is explicitly lexical
  and objective (for example, a document known to contain the query token),
  never semantic support.

The CLI adds `rank-corpus CORPUS --query-file FILE [--limit N]`, reusing the
strict bounded corpus and query loaders and the existing CLI JSON envelopes.
Invalid input exits 2 with an error envelope on stderr and empty stdout.
Existing verification, locate, report and evaluation commands are unchanged.

## Boundaries

Ranked retrieval is local, deterministic, and separate from exact citation
verification: it never assigns `EXACT_MATCH`, `QUOTE_MISMATCH`, semantic
support, contradiction, or factual truth. There is no vector database, hosted
model, embedding, automatic query rewriting, or provider key. BM25 is a lexical
proximity heuristic; corpus-specific tuning and multilingual tokenizer
evaluation remain open.

## Consequences

- Controlled fixtures can assert exact ordinal order and metrics, and stable
  JSON output can be compared byte-for-byte across runs.
- Future semantic adapters must remain optional and must not alter these
  lexical scores or verification statuses.
