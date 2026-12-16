# ADR 0007 — Additive Bounded `locate` Command

- **Status:** Accepted for the Phase 1 CLI increment
- **Date:** 2026-12-15
- **Scope:** an additive `locate` command and typed helper over exact literal
  single-document retrieval. No new retrieval algorithm, schema envelope,
  ranking, semantic assessment, network access, or change to existing commands
  and status meanings is introduced.

## Context

The exact literal iterator is available from Python but has no bounded terminal
workflow. `locate` must report verified source spans without serializing raw
citation objects or leaking source text, quotes, free-text metadata, or raw
input values. It must preserve the existing verifier and abstention behavior.

## Query fixture and loader

The command takes a document JSON file and a query file containing one UTF-8
JSON string. The decoded string is used as the literal query; it preserves
escaped CRLF and significant whitespace independently of editor line endings.
`load_query_string_file` reads it with the existing strict bounded JSON reader,
including duplicate/non-finite token rules and the existing size limit. This is
not a new object schema: it is a single JSON string value.

The fixture `examples/fixtures/water_query.json` decodes to the quote in
`examples/fixtures/water_citation.json`.

## Library helper and domain

```python
locate_literal_citations(
    document: Document,
    query: str,
    *,
    limit: int = 100,
) -> LocateResult
```

`limit` is a strict integer from 1 through 1000 (booleans rejected); the default
is 100. The helper validates the limit, uses `iter_literal_citations` to scan
the original document, consumes at most `limit + 1` candidates, and verifies
each selected candidate with `verify_citation` against the supplied document.
The extra candidate sets `truncated`; no total count is claimed. No hits is a
successful empty result.

The typed result contains the original document content hash, the existing
zero-based Unicode code-point offset convention with exclusive end, the returned
count, `truncated`, and hits with only:

- `start`, `end`;
- verifier `status` and `reason_code`.

It does not contain a raw `Citation`, document ID, version, title, source
metadata, source text, query, or quote. A candidate that unexpectedly fails
verification remains reported with its real status; the CLI then exits 1.
Retrieval never infers semantic support or factual truth.

## CLI contract

```powershell
python -m tekmerion locate examples/fixtures/water_document.json --query-file examples/fixtures/water_query.json --limit 10
```

`DOCUMENT` is required; `--query-file` is required; `--limit` defaults to 100.
The command reuses the existing success envelope:

```json
{
  "schema_version": "1.0",
  "kind": "tekmerion.cli_result",
  "command": "locate",
  "document_content_hash": "<64 hex>",
  "offset_convention": "zero-based Unicode code-point offsets with an exclusive end boundary",
  "returned_count": 1,
  "truncated": false,
  "hits": [
    {
      "start": 0,
      "end": 19,
      "status": "EXACT_MATCH",
      "reason_code": "exact_source_match"
    }
  ]
}
```

Invalid file types, missing or unreadable files, malformed UTF-8/JSON, excessive
size, empty or non-string query values, unpaired surrogates, invalid limits, and
other invalid data use the existing `tekmerion.cli_error` envelope on stderr
with exit code 2 and empty stdout. Errors use safe field-specific messages and
do not echo document/query content, paths, metadata, quote values, or raw input
values. Help and normal argparse syntax behavior remain available. The command
writes no files.

## Verification

Tests cover the water fixture at `[0,19)`, the earlier cross-window example at
`[20,80)`, overlapping `"aaaa"`/`"aa"` with limits 2 and 3, truncation with
bounded consumption, empty/no-match results, Unicode and whitespace offset
behavior, invalid files/limits/surrogates/size, forced verifier mismatch, and
sentinel checks proving no source/quote/metadata/raw-value leakage on success or
failure. Existing CLI commands, all 24 synthetic benchmark expectations, and
abstention behavior remain unchanged.
