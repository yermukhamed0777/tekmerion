# ADR 0018 — Best-passage span selection for ranked retrieval

**Status:** accepted for the bounded increment TEK-025
**Date:** 2026-12-22
**Amends:** ADR 0017 (span selection only)

## Context

ADR 0017 established bounded deterministic BM25 ranking with **one
representative span per document: the earliest matching token**. That choice
kept document ranking unambiguous, but it is not a useful span when query terms
co-occur later in the document.

Demonstrated defect: for the query `silicon refractive index` against a document
beginning `"silicon is a chemical element. ..."`, `rank_corpus` reported
`[0, 7) = "silicon"`, while the passage that actually contains the query terms
began much later. The returned offsets were correct but pointed at the least
informative occurrence of the rarest term.

## Decision

Select the **best-matching passage** instead of the earliest token, while
keeping every other ADR 0017 guarantee unchanged.

- `rank_corpus` gains `span_selection: "best_passage" | "earliest_token"`
  (default `"best_passage"`). `earliest_token` reproduces the previous
  behaviour exactly, so prior results remain reproducible.
- A candidate window starts at a query-token occurrence and extends at most
  `PASSAGE_MAX_TOKENS = 32` tokens. The window is trimmed to the last occurrence
  needed to reach its coverage, so the reported span stays tight and never
  includes trailing non-query tokens.
- Windows are ordered by **distinct query-token coverage descending**, then
  **passage token count ascending**, then **original start ascending**, then
  **original end ascending**. The choice is deterministic.
- Coverage is prioritised over position, so a later window that contains more of
  the query wins over an earlier window that contains less.
- Tightness is prioritised over repetition: repeated occurrences of the same
  query token do **not** widen a window. A single-token query therefore still
  reports a single-token span.
- **Document BM25 scores are unchanged.** `span_selection` affects only which
  offsets are reported, never the score or the hit ordering.
- Each hit now reports `span_selection`, `distinct_query_tokens` and
  `passage_token_count`. The envelope reports `span_selection`,
  `passage_max_tokens` and the passage ordering rule under `scoring`.
- `RANKING_SCHEMA_VERSION` moves from `1.0` to `1.1` because the meaning of a
  hit's `start`/`end` changed.
- Work stays bounded: a document with more than
  `MAX_PASSAGE_CANDIDATES = 4096` query-token occurrences is **rejected** with a
  `RetrievalValidationError` rather than silently sampled. `earliest_token`
  remains available as the bounded fallback.
- The CLI adds `rank-corpus ... --span-selection MODE`. Invalid modes exit 2
  with an error envelope on stderr and empty stdout.

## Boundaries

This is still lexical selection only. It does not assign verification status,
semantic support, contradiction, or factual truth, and it does not change
tokenization (Unicode `\w+` with `str.casefold()`, no normalization or
stemming). A "best passage" is a lexical proximity heuristic, not a claim that
the passage answers the query. There is still no vector database, embedding,
hosted model, query rewriting, or provider key.

Windows are token-horizon bounded, not sentence- or paragraph-aware. Sentence
segmentation, phrase matching, proximity scoring and multilingual tokenizer
evaluation remain open.

## Consequences

- Reported spans point at where the query terms co-occur instead of at the
  first occurrence of one term.
- Existing ADR 0017 fixtures keep their spans, because a single-token query and
  the Kazakh/Russian fixtures are already the tightest windows with maximal
  coverage. The 15 prior ranking tests pass unchanged.
- Consumers that pinned schema `1.0` must read `1.1`; `span_selection` is
  explicit in every envelope so the change is not silent.
- A very broad query against a very large document can now fail with a bounded
  error instead of returning an arbitrary early span. This is intentional:
  refusing is preferable to silently sampling.
