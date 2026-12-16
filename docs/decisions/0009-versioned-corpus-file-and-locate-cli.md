# ADR 0009 — Versioned Corpus File and `locate-corpus` CLI

- **Status:** Accepted for the Phase 1 files increment
- **Date:** 2026-12-16
- **Scope:** one self-contained `tekmerion.corpus` input reader and an additive
  `tekmerion locate-corpus` command. Existing document JSON, `DocumentCorpus`
  behavior, single-document locate, verification statuses, and benchmark
  expectations are unchanged. `DocumentCorpus.to_dict()` remains a safe summary;
  it does not gain raw text.

## Corpus file

The file is one strict UTF-8 JSON object, capped at 16 MiB before unbounded
reading:

```json
{
  "schema_version": "1.0",
  "kind": "tekmerion.corpus",
  "documents": [
    {
      "document_id": "A",
      "text": "aaaa",
      "version_id": "v1",
      "content_hash": "61be55a8e2f6b4e172338bddf184d6dbee29c98853e0a0485ecee7f27b9af0b4"
    }
  ],
  "expected_snapshot_id": "optional 64-hex snapshot"
}
```

`documents` is an ordered array of existing document payloads. It is parsed with
`document_from_payload`, so supplied content hashes must match their text and
document-level schema/type checks remain intact. The resulting records are
passed to `DocumentCorpus` in input order; duplicate identity pairs, conflicting
content, invalid identity encoding, and the existing 128-document/16 MiB
aggregate-text limits remain enforced. The serialized file cap may bind first
because JSON adds overhead. Empty collections and null optional metadata remain
valid.

`expected_snapshot_id` is optional. When supplied (including uppercase hex), it
must be a 64-character SHA-256 hex string and must equal the snapshot recomputed
with the existing canonical framing. Omission is allowed; an explicit JSON
`null` is a supplied invalid value and is rejected rather than treated as
omission. A mismatch rejects the file before any search. Snapshot equality
identifies only the defined ordered content triples, not source authenticity.
No new snapshot framing is introduced.

The reader uses the existing duplicate-key/non-finite-number strict JSON path.
Unsupported versions/kinds, missing/unknown fields, invalid types, malformed
UTF-8, excessive nesting, excessive numbers, and file-size violations raise
package errors. The reader is the only new corpus serialization path; it does
not write files or expose raw text in safe summaries.
The shared `max_bytes` API override is validated as a positive non-boolean
integer before opening a path, the extra byte must fit the platform read size,
invalid values raise `SerializationError` without I/O, and large valid overrides
use bounded incremental reads. These checks also protect legacy loaders that
share `_read_json_file`.

## CLI

```powershell
python -m tekmerion locate-corpus examples/fixtures/corpus.json --query-file examples/fixtures/corpus_query.json --limit 4
```

The command uses the existing JSON string query loader and `locate_corpus`.
Limits remain strict integers from 1 through 1000 (default 100), with at most
`limit + 1` candidates consumed globally. Each returned hit is verified against
its original document. The result is the existing safe corpus result: snapshot
ID, offset convention, returned count, truncated flag, and per-hit ordinal,
document content hash, local exclusive-end offsets, status, and reason code.

Exit code 0 means the command succeeded, including a valid zero-hit result;
exit code 1 means a reported candidate failed verification; exit code 2 means
invalid input with empty stdout and one structured stderr error. Output never
contains query, passages, paths, document/version labels, arbitrary metadata,
unexpected keys, or raw exception values. Corpus/query loader failures use
safe field-specific messages rather than raw nested field errors; sentinel tests
cover nested unknown field names and both streams.

## Fixtures and verification

`examples/fixtures/corpus.json` uses the exact IDs, version labels, and strings
from `examples/corpus_locate.py` and carries snapshot ID
`a15bf6dd17e918dfe30493278b9fc3d3c30a62fe3d233ef59c29119b77a31fd3`;
`corpus_query.json` contains the JSON string `"aa"`. Tests cover duplicate
identity pairs, equal text under distinct IDs, stale supplied hashes, reordering
with a stale expected snapshot, altered text, empty corpora, malformed nested
records, all document/text/file limits, strict JSON failures, 3 + 1 + 3 hits,
limits 3/4/7, zero hits, forced mismatch exit 1, and sentinel non-leakage for
success, invalid inputs, and forced mismatch.
