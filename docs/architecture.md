# Tekmerion Architecture

**Status:** Phase 0 foundation, version 0.1.0.dev0.

## 1. Design intent

Tekmerion separates questions that are often collapsed into one score:

1. Does the document exist in the supplied evidence set?
2. Is it the expected content version?
3. Are the offsets valid?
4. Does the quoted text equal the source slice?
5. Is the passage semantically related to the claim?
6. Does it support or contradict the claim?
7. Should the system abstain?

Phase 0 makes questions 1–4 deterministic. Questions 5–6 are explicit labels
supplied by a human, a documented procedure, or a future optional adapter.
Question 7 is a configurable policy over those facts. No step produces a single
opaque "truth score".

## 2. Component map

```text
documents.hashing ---- documents.models ---- citations.models
        |                     |                     |
documents.normalization       |               citations.spans
                              |                     |
                              +-------- citations.verification
                                                      |
claims.models ---- evidence.models ---- evidence.relationships
        |                  |
        +-------- policies.abstention
                           |
               evaluation.metrics ---- evaluation.runner
                                          |
                                     io.json_io ---- cli
```

The CLI and JSON loader use the same models and verifier as Python callers.
The reversible-window path is separate:
`Document -> documents.chunks -> Citation`; mapped citations are then checked by
the same verifier.
The exact literal retrieval path is
`Document -> retrieval.iter_literal_citations -> Citation`; the additive bounded
locate workflow is
`Document + query -> retrieval.iter_literal_citations -> locate.locate_literal_citations -> verify_citation`.
The version-aware corpus path is
`Document records -> corpus.DocumentCorpus -> locate.locate_corpus -> verify_citation`.
The file path is
`corpus JSON -> io.json_io.load_corpus_file -> DocumentCorpus -> locate.locate_corpus`.
Production code does not import examples, and every displayed candidate is
checked by the same verifier.

## 3. Modules

| Module | Responsibility |
|---|---|
| `documents.hashing` | SHA-256 over original UTF-8 text, digest validation |
| `documents.models` | Immutable `Document`, metadata, computed content hash, payload parsing |
| `documents.normalization` | Read-only NFC/NFD diagnostics; no text rewriting |
| `documents.chunks` | Immutable fixed-window records and chunk-local-to-absolute citation mapping |
| `retrieval` | Lazy exact single-document literal citation candidates |
| `corpus` | Ordered bounded version-aware document snapshots and snapshot IDs |
| `locate` | Bounded locate orchestration, safe result fields, and deterministic verification |
| `citations.models` | Untrusted citation/span request with optional ID and version label |
| `citations.spans` | Zero-based Unicode code-point offset checks |
| `citations.verification` | Structured deterministic verification statuses |
| `claims.models` | Claim with optional language and evidence references |
| `evidence.relationships` | Explicit `SUPPORTS`, `CONTRADICTS`, `INSUFFICIENT`, `NOT_EVALUATED` labels |
| `evidence.models` | Evidence item with citation and required annotation source for assessed labels |
| `policies.abstention` | Configurable respond/abstain policy, structured reasons, explanation |
| `evaluation.metrics` | Counts, guarded precision/recall, per-category metrics |
| `evaluation.runner` | Case/dataset/report models and deterministic runner |
| `io.json_io` | Versioned document/citation/dataset/corpus JSON, strict query-string loading, file limits |
| `cli` | `verify`, `locate`, `locate-corpus`, and `evaluate` with structured JSON output and exit codes |

## 4. Deterministic verification flow

```text
citation payload (object or Citation)
  -> structural validation
  -> locate document by document_id
  -> compare expected content hash and optional version label
  -> validate Unicode-code-point span
  -> exact source-slice comparison
  -> EXACT_MATCH or one explicit rejection status
```

The exact precedence is:

1. malformed citation structure;
2. missing or non-matching document;
3. content-hash or version-label mismatch;
4. invalid span;
5. quote mismatch;
6. exact match.

Malformed structure is checked first because later checks require valid fields.
Version identity is checked before text comparison so a citation against a
different document version is not misclassified as a quote mismatch.

Chunk-local mapping sits outside this flow and does not produce a verification
status. `map_chunk_span` validates the chunk against the original document and
validates the local span before adding the absolute chunk start; it raises
`ChunkValidationError` for stale/altered records or invalid local spans. It
passes the quote through unchanged, so the same verifier still decides
`EXACT_MATCH` or `QUOTE_MISMATCH`.

Each result includes a status, stable reason code, a short message, and where
available the document/citation IDs, offsets, expected/actual hashes, expected/
actual versions, and quote length. The verifier deliberately does not return
the quoted passage or source text. An exact match certifies only text/offset
agreement for the supplied version.

## 5. Content identity and span conventions

`Document.content_hash` is:

```text
sha256(original_text.encode("utf-8")).hexdigest()
```

It is computed by the immutable model and is not accepted from the caller at
construction. When a document is loaded from JSON, a supplied `content_hash` is
checked against the computed value; a mismatch rejects the record rather than
silently recomputing it. The hash is a content-integrity mechanism, not a
signature and not proof of origin.

Offsets are zero-based Unicode code-point indices with an exclusive end:

```text
0 <= start < end <= len(text)
quote == text[start:end]
```

No Unicode normalization, newline conversion, case folding, whitespace
collapsing, or BOM removal is applied to document text. Normalization
diagnostics never modify a document or its offsets.

`DocumentChunk.chunk_id` is a SHA-256-derived identity over canonical JSON
containing the document ID, version ID, full content hash, and absolute window
bounds. The chunk text is the exact original slice. Chunk construction checks
local metadata and length, including UTF-8-encodable document/version identity
strings; an invalid surrogate raises `ChunkValidationError` without echoing the
value. Mapping rechecks the slice and document identity against the supplied
original, so a tampered or stale chunk cannot manufacture plausible absolute
offsets. Chunk records are not JSON-serialized in this increment.

## 6. Claims, evidence, and abstention

`Claim.evidence_ids` may reference multiple evidence items. `Evidence` holds one
citation and one relationship label. `NOT_EVALUATED` is the default. Any other
label must include a non-empty `relationship_source` identifying the supplying
human, procedure, or optional adapter. The library records that provenance but
does not verify the semantic correctness of the label.

The abstention evaluator first verifies each citation, then applies the policy:

- citations present;
- document found;
- version consistent;
- exact citation;
- semantic assessment completeness;
- supporting/contradicting thresholds.

The decision contains the action, structured reasons, per-evidence verification
results, evidence counts, the policy used, and an explanation. "Abstain" means
policy requirements failed; it does not mean the claim is false.

## 7. Evaluation

`EvaluationDataset` is a named, non-empty, ordered set of `EvaluationCase`
records. Each case contains a document (or null), an unvalidated raw citation
payload, an expected status, and a binary expected acceptance. Acceptance means
the verifier returns `EXACT_MATCH`.

The runner passes each case through the same `CitationVerifier`; it does not
reimplement verification. Reports include:

- total, accepted, and rejected cases;
- exact-match successes, expected-rejection successes;
- unexpected acceptances and unexpected rejections;
- precision and recall for acceptance classification, or `null` when a
  denominator is zero;
- status matches/mismatches against the explicit expected status;
- per-category metrics and all case results.

The synthetic benchmark is a regression fixture, not evidence of real-world
accuracy. Expected labels are authored explicitly in the generator. The
generator computes only hashes and valid offsets from authored text.

## 8. JSON interdependence and file formats

All file formats use `schema_version: "1.0"` and an explicit kind:

- `tekmerion.document`;
- `tekmerion.citation`;
- `tekmerion.evaluation_dataset`.

A document file:

```json
{
  "schema_version": "1.0",
  "kind": "tekmerion.document",
  "document": {
    "document_id": "example",
    "text": "Example source text.",
    "version_id": "1",
    "content_hash": "..."
  }
}
```

A citation file has the same envelope with `kind: "tekmerion.citation"` and a
`citation` field. The citation field is intentionally validated by the
verifier, not by the file loader, so malformed citation payloads receive a
structured `MALFORMED_CITATION` status.

Evaluation dataset cases contain document payloads (or null) and raw citation
payloads. Unknown fields, duplicate JSON keys, and non-finite JSON tokens are
rejected. JSON is the only supported serialization format for untrusted input;
no pickle, YAML object construction, or code execution is used.

The CLI file readers default to a 16 MiB limit. The Python API accepts
additional caller-managed resource limits.

`DocumentChunk` has no JSON schema in this increment. Chunk records are
in-memory values; any future interchange format needs a separate versioned
schema decision.

## 9. Extension points

- **Semantic assessment adapters:** future local or hosted models may supply
  `EvidenceRelationship` values through a documented adapter, but must preserve
  `relationship_source` and remain outside deterministic statuses.
- **Retrieval/chunking:** fixed-window chunks, mapping, and exact
  single-document literal retrieval now exist; general retrieval systems can
  supply documents and citation spans and must preserve that original mapping.
  New ranking, multi-document search, or export formats remain outside the
  current increment.
- **Human annotation:** annotation records can populate relationships and
  relationship sources without pretending to be model output.
- **Vector databases / evaluation libraries:** optional integrations may
  consume or produce JSON records; the core does not require them.
- **Multilingual datasets:** more human-annotated data can be added as separate
  provenance-labeled datasets, not folded into the synthetic benchmark.
- **Authentication/signatures:** future source-authenticity work would need
  signatures or trusted retrieval, not merely a content hash.

## 10. Deliberate omissions

Phase 0 does not include a web backend, authentication, vector database,
embedding retrieval, LLM provider SDK, semantic classifier, or human-annotation
UI. The current Phase 1 increment adds fixed-window chunks, validated mapping,
exact single-document literal retrieval, a bounded `locate` command, and
bounded exact literal search over an ordered in-memory corpus snapshot, a
versioned corpus input file, and the `locate-corpus` command. It does not add a
general or ranked retrieval engine, filesystem crawler, corpus output format,
or arbitrary retrieval object schema. No empty module is provided for each
future idea. The interfaces above are the boundaries where those components can
be introduced without changing the deterministic verifier.
