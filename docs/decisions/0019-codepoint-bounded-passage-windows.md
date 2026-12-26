# ADR 0019 — Code-point-bounded passage windows with IDF weighting

**Status:** accepted for the bounded increment TEK-026
**Date:** 2026-12-22
**Amends:** ADR 0018 (window bound, scoring order, and module location only)
**Amends:** ADR 0017 (envelope schema addition only)

## Context

ADR 0018 selected the best-matching passage by counting **distinct query
tokens** inside a window measured in **tokens**. Two limits followed:

1. The window bound was expressed in tokens, so a document with very long
   tokens (CJK without spaces, long identifiers) could admit a passage that
   covers thousands of code points while still satisfying a 32-token horizon.
2. All query terms counted equally. A window that captures one rare term and
   one ubiquitous term scored the same as a window that captures two rare
   terms, so an article-wide stopword could outrank a specific technical term.

The token scanner also derived offsets from a per-token casefold without an
explicit raw-slice contract. Nothing was wrong today, but the invariant was
implicit: `"ß".casefold() == "ss"` and `"İ".casefold() == "i\u0307"` change
code-point length, so any future refactor that casefolded first and mapped
back would silently corrupt every span.

## Decision

Move passage localisation into a dedicated module
`tekmerion/src/tekmerion/passage_ranking.py` (about 260 lines) and make
`tekmerion/ranking.py` a thin delegate. `ranking.py` shrinks; the substantive
logic lives in the new module, per the anti-monolith rule.

- **Raw-string token scan.** `scan_token_spans(text)` walks the untouched
  document string once and stores `TokenSpan(raw, folded, start_cp, end_cp)`
  where `raw is text[start_cp:end_cp]` exactly. `folded` is derived from that
  slice alone and is never used to compute or repair an offset. Code-point
  offsets are recorded on raw text **first**; only then are units converted.
- **Two-stage scoring.** Document BM25 is unchanged and still computed first.
  Inside each matching document the representative passage is chosen second.
- **Two-pointer window sweep.** Windows start on a matched query term and are
  extended by a monotonically advancing right pointer bounded by
  `window_codepoints` code points **and** `PASSAGE_MAX_TOKENS` tokens. The
  left pointer advances one matched occurrence at a time, and the window keeps
  a per-term deque of occurrence positions, so the sweep is O(M · T) for M
  matched occurrences and T distinct query terms. There is no nested rescan, no
  substring search, and no regex backtracking; the existing
  `MAX_PASSAGE_CANDIDATES = 4096` occurrence ceiling is still enforced by
  rejection, never by sampling.
- **Ordering.** Candidate windows are ranked by
  `distinct query-term IDF coverage` descending, then `IDF density per passage
  token` descending, then `passage token count` ascending, then `start_cp`
  ascending, then `end_cp` ascending. Coverage remains primary so a later dense
  passage still beats an earlier sparse one; density is what prefers the tight
  window over the long one when coverage ties.
- **Trimming.** The winning window is trimmed to the last matched occurrence
  needed for its coverage, so no trailing non-query tokens are reported.
- **Oversized matches.** Count every match toward the occurrence ceiling.
  Only whole tokens that fit can anchor a best-passage window. If no match in
  a matching document fits, raise `RetrievalValidationError` so the caller can
  widen the window or explicitly request `earliest_token`.
- **Explicit units.** `span_units_for_document` converts the chosen code-point
  span through `tekmerion.span_units.convert_offset_span`, so every hit carries
  lossless `codepoint`, `utf8-byte` and `utf16-unit` bounds that round-trip
  through `verify_offset_span`.
- **New parameter.** `rank_corpus(..., window_codepoints=240)` with
  `MIN_WINDOW_CODEPOINTS = 8` and `MAX_WINDOW_CODEPOINTS = 65536`; values that
  are `bool`, non-integer, or out of range raise `RetrievalValidationError`.
  The CLI exposes `rank-corpus ... --window-codepoints N` and exits 2 on an
  invalid value with an error envelope on stderr and empty stdout.
- **Schema.** `RANKING_SCHEMA_VERSION` moves `1.1` → `1.2`. The envelope gains
  `passage_window_codepoints` at top level and under `scoring`, and the
  `scoring.passage_order` string now states the IDF rule. `span_selection`
  semantics, hit ordering and document scores are unchanged.

## Boundaries

This is still lexical selection. No `SUPPORTS`/`CONTRADICTS`, NLI, fuzzy
matching, embeddings, or semantic labels are introduced anywhere. A denser
window is not evidence that the passage answers the query. Sentence- and
paragraph-aware windows, phrase/proximity scoring, and multilingual tokenizer
evaluation remain open.

`window_codepoints` is a bound, not a target: a dense three-term passage still
trims to three tokens even with the default 240 code points.

## Consequences

- Spans stay inside a code-point budget that a reviewer can sanity-check
  against the raw document, independently of token density.
- Rare technical terms now outrank ubiquitous ones when coverage ties.
- The casefold invariant is enforced structurally: the folded form of a token
  is data attached to a raw span, never an index space.
- Measured cost on a 61,250-character document with 3,750 matched occurrences
  of a three-term query: 21.2 ms for the whole `rank_corpus` call, including
  the O(N) unit conversion.
- All 13 ADR 0018 passage tests and the 15 ADR 0017 ranking tests pass
  unchanged, because the earlier fixtures are already the tightest maximal-
  coverage windows.
