# Tekmerion

Tekmerion is an open-source, provider-independent evidence and citation
verification framework for AI and research applications. It separates
deterministic source integrity checks from semantic claim support.

**Status:** Phase 0 development foundation (`0.1.0.dev0`) plus an in-progress
Phase 1 chunk-mapping, exact literal retrieval, versioned corpus input, and
bounded version-aware corpus-locate increment. It is not a production verification service, a
semantic truth engine, or a generic AI chatbot.

## What it does

- Models documents with deterministic SHA-256 content hashes.
- Represents citations with zero-based Unicode code-point spans.
- Checks source identity, expected content version, offset bounds, and exact
  quoted text.
- Splits documents into deterministic fixed-size windows with stable identities
  and maps chunk-local spans back to original code-point offsets.
- Finds every literal occurrence of a quote in one original document, including
  overlapping occurrences, and leaves verification to the deterministic
  verifier.
- Builds immutable ordered snapshots of bounded document versions and locates
  literal candidates across them with global limits and document-local offsets.
- Reads ordered corpus snapshots from a strict versioned JSON input file and
  exposes a `locate-corpus` CLI using the same safe result fields.
- Returns structured statuses rather than a single opaque confidence score.
- Models claims, multiple evidence items, and explicit evidence relationships
  (`SUPPORTS`, `CONTRADICTS`, `INSUFFICIENT`, `NOT_EVALUATED`).
- Applies a configurable abstention policy with reason codes and an explanation.
- Runs reproducible evaluation on a synthetic multilingual benchmark with
  precision/recall that are `null` when mathematically undefined.
- Works offline with no AI provider key and no runtime dependencies.

Tekmerion is infrastructure for other applications. It is not another chatbot
and does not perform model inference, semantic claim assessment, vector search,
or general retrieval. The chunk API is a narrow fixed-window mapping layer; a
separate exact literal iterator searches one supplied document and proposes
candidates for verification.

## What an exact match means

`EXACT_MATCH` means the quoted passage matches the identified source version at
the supplied character offsets. It does **not** mean:

- the source is authentic or trustworthy;
- the claim is true;
- the passage supports the claim;
- the source is current;
- semantic similarity has been assessed.

An exact quotation can be attached to a false or unsupported claim. The
deterministic verifier never assigns semantic support. That relationship must
be supplied by a human, a documented procedure, or a future optional adapter.

## Installation

Python 3.10 or newer is required. Tekmerion's runtime dependency list is empty.

The source is published at <https://github.com/yermukhamed0777/tekmerion>
under the MIT license; see [SECURITY.md](SECURITY.md) for the vulnerability
reporting URL. These docs were checked against commit `0994288` before this
change. The GitHub Actions workflow targets Ubuntu Python 3.10–3.14 plus a wheel
build/install.

**This project is not published to PyPI.** PyPI `tekmerion` `0.2.0` is a
different package: the `tekmerion-0.2.0-py3-none-any.whl` `METADATA` states

```text
License: All rights reserved. (c) 2026 Axiovex Systems, LLC
```

That `METADATA` has no `Author:` line, and the PyPI JSON `info.author` is
`null` (the listed PyPI owner is `tpierson`). Do **not** install this project
with `pip install tekmerion`; that command installs the unrelated package.
Clone this GitHub repository and install the local checkout instead:

```bash
git clone https://github.com/yermukhamed0777/tekmerion.git
cd tekmerion
```

Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -e ".[dev]"
```

Linux/macOS (POSIX shell):

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

The development extra installs pytest, coverage, Ruff, mypy, and build. The
original local Windows validation used Python 3.14.6; CI targets Python
3.10–3.14.

With that environment active, these verify and evaluate examples work from a
fresh checkout using forward-slash paths on Linux/macOS (and on Windows):

```bash
python -m tekmerion verify examples/fixtures/water_document.json examples/fixtures/water_citation.json
python -m tekmerion evaluate datasets/synthetic/citation_benchmark.json
```

## Fresh-checkout quick starts

With the environment from Installation active, these two commands run from a
fresh checkout after installing the package.

### Verify an exact citation

Windows (PowerShell):

```powershell
python -m tekmerion verify examples\fixtures\water_document.json examples\fixtures\water_citation.json
```

Linux/macOS (POSIX shell):

```bash
python -m tekmerion verify examples/fixtures/water_document.json examples/fixtures/water_citation.json
```

### Batch drift check

Windows (PowerShell):

```powershell
python -m tekmerion check-drift-batch examples\fixtures\corpus.json examples\fixtures\drift_batch_unchanged.json --target-ordinal 1
```

Linux/macOS (POSIX shell):

```bash
python -m tekmerion check-drift-batch examples/fixtures/corpus.json examples/fixtures/drift_batch_unchanged.json --target-ordinal 1
```

The first returns `EXACT_MATCH`; the second reports two unchanged items and
exits 0.

## Python quick start

```python
from tekmerion import Citation, CitationVerifier, Document

document = Document(
    document_id="example-001",
    text="Water freezes at 0°C under standard conditions.",
)

citation = Citation(
    document_id=document.document_id,
    document_hash=document.content_hash,
    start=0,
    end=19,
    quote="Water freezes at 0°",
)

result = CitationVerifier().verify(
    document=document,
    citation=citation,
)

print(result.status.value)  # EXACT_MATCH
print(result.is_exact_match)  # True
print(document.content_hash)
```

The quote `"Water freezes at 0°"` has 19 Unicode code points. The old-style
`Citation` fields are intentionally not validated at construction time because
citations may come from untrusted input; the verifier validates them and
returns `MALFORMED_CITATION` or `INVALID_SPAN` where appropriate.

## CLI

The repository contains versioned example files generated by the same script
that produces the synthetic benchmark:

```powershell
python -m tekmerion verify .\examples\fixtures\water_document.json .\examples\fixtures\water_citation.json
python -m tekmerion locate .\examples\fixtures\water_document.json --query-file .\examples\fixtures\water_query.json --limit 10
python -m tekmerion locate-corpus .\examples\fixtures\corpus.json --query-file .\examples\fixtures\corpus_query.json --limit 4
python -m tekmerion evaluate .\datasets\synthetic\citation_benchmark.json
```

The installed `tekmerion` console script exposes the same commands.

- `verify`: exit code 0 for `EXACT_MATCH`, 1 for any structured non-match, and
  2 for invalid CLI/file input.
- `evaluate`: exit code 0 only when every case matches its expected status and
  acceptance outcome, 1 for an evaluation mismatch, and 2 for invalid input.
- `locate`: exit code 0 when every reported candidate verifies exactly, 1 when a
  reported candidate does not verify, and 2 for invalid files or limits.
- `locate-corpus`: exit code 0 for a successful bounded corpus search (including
  zero hits), 1 when any reported candidate fails verification, and 2 for
  invalid corpus/query files or limits.

Results are JSON. Errors are JSON on standard error with exit code 2. Unicode
in results is escaped as JSON ASCII for terminal portability; decoding the JSON
recovers the original text.

### Locate example

`locate` searches one original document for a literal query supplied as a JSON
string file, then verifies each reported candidate against that document. It
returns at most the requested number of hits (default 100, range 1 through 1000)
and reports `returned_count` and `truncated` without claiming a total count. The
query file preserves significant whitespace and escaped CRLF; it is not a
citation object and contains no offsets. The example fixture decodes to the
quote in `water_citation.json`.

```powershell
python -m tekmerion locate .\examples\fixtures\water_document.json --query-file .\examples\fixtures\water_query.json --limit 10
```

The result contains the original document content hash, the zero-based
exclusive-end offset convention, and `start`, `end`, `status`, and `reason_code`
for each hit. It never serializes raw citation objects, source text, the query,
or free-text metadata. Invalid files, query values, limits, and other invalid
data use a safe field-specific JSON error on stderr with exit code 2 and empty
stdout; paths and raw values are not echoed. The command writes no files. See
[ADR 0007](docs/decisions/0007-bounded-locate-command.md).

### Locate-corpus example

`locate-corpus` reads an ordered `tekmerion.corpus` JSON file, validates any
supplied document hashes and optional expected snapshot ID, then runs the same
bounded literal search as the Python helper. The fixture corresponds to A v1,
A v2, and B v1 from the corpus example and expects snapshot
`a15bf6dd17e918dfe30493278b9fc3d3c30a62fe3d233ef59c29119b77a31fd3`.
Omitting `expected_snapshot_id` is allowed; if the field is present it must be a
valid 64-hex snapshot string, and explicit `null` is rejected.

```powershell
python -m tekmerion locate-corpus .\examples\fixtures\corpus.json --query-file .\examples\fixtures\corpus_query.json --limit 4
```

The query is `"aa"`; limits 3 and 4 truncate, limit 4 ends at document ordinal
1 `[1,3)`, and limit 7 returns all seven with `truncated=false`. A valid
zero-hit search exits 0, and any reported verification failure exits 1. Results
contain no query, passages, paths, document/version labels, arbitrary metadata,
or unexpected keys; corpus/query loader failures are reduced to safe field
specific errors. The file is input-only and capped at 16 MiB. See
[ADR 0009](docs/decisions/0009-versioned-corpus-file-and-locate-cli.md).

## Verification statuses

| Status | Meaning |
|---|---|
| `EXACT_MATCH` | The quote equals the source slice for the supplied document version and offsets |
| `DOCUMENT_NOT_FOUND` | No matching document was supplied or the document ID differs |
| `VERSION_MISMATCH` | The expected content hash or optional version label differs from the supplied document |
| `INVALID_SPAN` | Offsets are negative, reversed, out of range, zero-length, or not integers |
| `QUOTE_MISMATCH` | The offsets are valid, but the quote does not equal that source slice |
| `MALFORMED_CITATION` | Required fields are missing/wrong type, the hash format is invalid, or the citation object is malformed |

The verifier reports explicit reason codes and selected hashes, versions, and
offsets. It does not echo the document text or the quoted passage in its
result.

## Offsets, Unicode, and normalization

Offsets are **zero-based Unicode code-point offsets with an exclusive end
boundary**. Python string indexing uses code points. A combining mark is its own
code point and must be counted separately. For source text `text`, a valid
non-empty span satisfies:

```text
0 <= start < end <= len(text)
text[start:end] == quote
```

Tekmerion does not silently normalize source text. If a source is stored in NFD
and a citation quote is written in NFC (or vice versa), the exact comparison can
correctly fail. Normalization must be an explicit upstream decision that
preserves the original bytes/text and documents the offset mapping.

Read-only diagnostic helpers (`is_nfc`, `is_nfd`, `normalization_info`) report
Unicode form without changing a document, hash, or span. English, Russian, and
Kazakh text are covered by tests and the synthetic benchmark.

## Document hashing

```text
content_hash = SHA-256(original_text encoded as UTF-8).hexdigest()
```

- No Unicode normalization is applied.
- No newline conversion or BOM removal is applied to the text before hashing.
- A JSON file may have a UTF-8 BOM; the JSON reader strips the file-level BOM
  before parsing, while BOM characters inside the text value remain part of the
  text.
- Hash equality establishes content integrity, not source authenticity or
  factual accuracy.

`Document.from_dict` rejects a supplied `content_hash` that does not match the
text rather than silently recomputing it.

## Reversible document chunks (Phase 1 increment)

`chunk_document` splits an immutable document into deterministic windows.
Each `DocumentChunk` keeps the original `document_id`, `version_id`, full
`content_hash`, absolute `[start, end)` code-point offsets, and exact slice
text. Its `chunk_id` is a stable SHA-256-derived identity over the document
identity, version, full content hash, and window offsets.

Chunk construction requires `document_id` and `version_id` to be
UTF-8-encodable. An isolated high or low surrogate raises `ChunkValidationError`
without echoing the identity value or chunk text; valid multilingual identifiers
are preserved and used byte-for-byte in chunk identity.

`map_chunk_span` maps a nonempty span inside a chunk back to absolute source
offsets. It first checks the chunk against the supplied original document:
document ID, version, full content hash, bounds, and exact slice text. A stale
or altered chunk raises `ChunkValidationError`; the mapper never silently
repairs it, searches for a quote, or normalizes text. The caller's quote is
passed through unchanged, and the original version label is retained.

```python
from tekmerion import Document, chunk_document, map_chunk_span, verify_citation

document = Document(document_id="chunk-demo", text="alpha beta alpha")
chunks = chunk_document(document, size=6, overlap=3)
citation = map_chunk_span(
    document,
    chunks[0],
    local_start=0,
    local_end=5,
    quote="alpha",
)

print(chunks[0].chunk_id)
print(citation.start, citation.end)  # 0 5
print(verify_citation(document, citation).status.value)  # EXACT_MATCH
```

Window sizes must be positive integers and `0 <= overlap < size`; booleans are
rejected. Empty documents yield no chunks. The deterministic advance is
`size - overlap`; the algorithm stops when the document end is reached, so there
are no gaps, empty chunks, or redundant final window. With zero overlap,
concatenating chunk texts reconstructs the document exactly.

This mapping layer is not a semantic or factual verifier. The quoted text is
compared only by `verify_citation` against the original document, so a changed
quote remains changed and fails with `QUOTE_MISMATCH`. A quote that is not fully
contained in any window may be missed. The chunk API itself does not implement
literal search, deduplication, or retrieval; the offline chunk example shows a
caller-side window workflow:

```powershell
python examples/chunked_citation.py
```

That example maps overlapping-window candidates, deduplicates them by document
identity, version, hash, and absolute bounds, retains distinct occurrences,
shows `EXACT_MATCH`, changed-quote failure, and stale-version rejection, and
prints no source passages.

No JSON serialization format is added for chunks, and no runtime dependency is
introduced. See
[ADR 0005](docs/decisions/0005-reversible-document-chunks.md) for the decision
and limitations.

## Exact single-document literal retrieval (Phase 1 increment)

`iter_literal_citations(document, quote)` scans the original
`Document.text` directly with literal `str.find`. After each start it advances
one code point, so overlapping occurrences are retained. It yields `Citation`
candidates in ascending absolute start order with the supplied document ID,
version, full content hash, exclusive end, and unchanged caller quote. It does
not materialize a chunk list or occurrence list.

```python
from tekmerion import Document, iter_literal_citations, verify_citation

document = Document(document_id="demo", text="aaaa")
citations = list(iter_literal_citations(document, "aa"))
print([(citation.start, citation.end) for citation in citations])
# [(0, 2), (1, 3), (2, 4)]
print([verify_citation(document, citation).status.value for citation in citations])
```

Input validation is immediate. Invalid document or quote types, empty quotes,
or isolated surrogates in document identity metadata or the quote raise
`RetrievalValidationError`; diagnostics do not echo values, text, or quotes.
Whitespace-only queries are valid and are not trimmed. The iterator performs no
case folding, Unicode normalization, regex interpretation, fetching, ranking,
source logging, semantic labelling, or new schema serialization. An empty
document or no occurrence yields no candidates; a zero-hit result describes only
the supplied document and quote.

Retrieval proposes candidates only. Every displayed candidate must still be
passed to `verify_citation` against the original document; the verifier alone
returns `EXACT_MATCH` or a rejection status.

The offline demonstration reuses the synthetic fixture from the old chunk demo
without making production code import examples:

```powershell
python examples/literal_citation_retrieval.py
```

It compares the old chunk demo's four raw mappings and two distinct occurrences
with direct search, shows both `[37,52)` and `[124,139)`, and demonstrates that
the `[20,80)` quote missed by 72-character windows with overlap 36 now verifies
from the original document. It prints only counts, bounds, and statuses.
[ADR 0006](docs/decisions/0006-literal-quote-retrieval.md) records the interface,
domain, failures, and limits.

The additive `tekmerion locate` command is the bounded terminal workflow over
this iterator; [ADR 0007](docs/decisions/0007-bounded-locate-command.md) records
its limit, truncation, safe-output, and error contract.

## Ordered corpus snapshots and multi-document locate

`DocumentCorpus` is an immutable ordered collection of at most 128 existing
`Document` records and 16 MiB of aggregate UTF-8 source text. It validates
incrementally and rejects unordered containers, wrong types, invalid identity
encoding, duplicate `(document_id, version_id)` pairs, and conflicting content
for one pair. Different versions of one ID and equal text under distinct IDs are
allowed. Its versioned canonical snapshot ID hashes ordered `(document_id,
version_id, content_hash)` triples with unambiguous length framing; it is a
search-snapshot identifier, not source authenticity evidence.

`locate_corpus(corpus, query, *, limit=100)` iterates documents in corpus order,
then ascending start within each document, without joining text or deduplicating
across versions. It consumes at most `limit + 1` candidates globally and
verifies each returned hit against its original document. Results report the
snapshot ID, zero-based document ordinal, document content hash, document-local
exclusive-end offsets, status/reason, returned count, and truncated flag; they
do not serialize raw text, query, passages, paths, or free-text metadata.
Identical content hashes remain distinct through the ordinal.

Run the synthetic demonstration:

```powershell
python examples/corpus_locate.py
```

It uses A v1 (`aaaa`), A v2 (`baa`), and B v1 (`aaaa`), where the search has
3 + 1 + 3 hits. Limit 3 reports truncation, limit 4 ends at document 1 span
`[1,3)`, and limit 7 reports no truncation. Documents 0 and 2 share a content
hash but are distinct corpus ordinals. The example writes no file. No CLI or
on-disk corpus format is added by that example; [ADR 0008](docs/decisions/0008-version-aware-corpus-locate.md)
records the corpus contract. The separate [ADR 0009](docs/decisions/0009-versioned-corpus-file-and-locate-cli.md)
adds the versioned corpus input and `locate-corpus`; [ADR 0010](docs/decisions/0010-versioned-corpus-report-replay.md)
adds bounded report export and local replay.

## Corpus reports and local replay

`export-report` writes a new `tekmerion.corpus_report` file exclusively from a
bounded corpus search; it never overwrites an existing path. `replay-report`
reads a report, a local corpus, and a caller-supplied query, recomputes the
snapshot and bounded result, and verifies every reported hit. Exit 0 requires a
matching/reproduced report with all hits verified; differing results or failed
replay verification exit 1; invalid data/I/O exits 2 with empty stdout and a
safe stderr error. Reports contain no query, passages, paths, metadata, or
timestamps, but hashes, counts, and offsets can still reveal information and are
for local use. A replay match cannot identify the original query, prove
authorship/authenticity, recover omitted hits, or assess semantic truth; two
different zero-hit queries can produce identical report bytes.

## Supplied citation batch audit

`verify-batch` audits a bounded ordered `tekmerion.citation_batch` JSON file
against a local corpus:

```powershell
python -m tekmerion verify-batch examples/fixtures/corpus.json examples/fixtures/citations_mixed.json
```

Each batch item supplies an explicit zero-based document ordinal and an
untrusted citation payload. The exact corpus snapshot is required before any
item is verified; citation payloads are passed unchanged to the existing
verifier, with no search, quote relocation, version guessing, or hash filling.
The result reports the snapshot, total, counts for every existing verification
status, `all_exact`, and ordered index/ordinal/status/reason rows. Exit 0 means
all exact, exit 1 means a processed batch with failures, and exit 2 means
invalid data/I/O with empty stdout and a safe stderr error. See
[ADR 0011](docs/decisions/0011-supplied-citation-batch-verification.md).

## Build a corpus from local UTF-8 files

`build-corpus` imports explicitly listed regular local UTF-8 text files into a
new versioned corpus file. The output contains the entire original text and
document identifiers; paths are never stored as metadata. Existing outputs,
including input files, are never overwritten, and validation failures write
nothing. Newlines, whitespace, combining marks, and a leading U+FEFF are
preserved exactly (a leading UTF-8 BOM becomes text at offset 0). The importer
rejects directories, special files, glob expansion requests, URLs, network
paths, duplicate identity/version pairs, invalid UTF-8, and aggregate text or
serialized JSON over the 16 MiB limits.

From `tekmerion/`, create three scratch files with no trailing newlines and
build the example corpus:

```powershell
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
$scratch = Join-Path ([System.IO.Path]::GetTempPath()) ("qr-corpus-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $scratch
Set-Content -LiteralPath (Join-Path $scratch "a_v1.txt") -Value "aaaa" -NoNewline -Encoding ascii
Set-Content -LiteralPath (Join-Path $scratch "a_v2.txt") -Value "baa" -NoNewline -Encoding ascii
Set-Content -LiteralPath (Join-Path $scratch "b_v1.txt") -Value "aaaa" -NoNewline -Encoding ascii
& $py -B -m tekmerion build-corpus --document A v1 (Join-Path $scratch "a_v1.txt") --document A v2 (Join-Path $scratch "a_v2.txt") --document B v1 (Join-Path $scratch "b_v1.txt") --output (Join-Path $scratch "corpus.json")
& $py -B -m tekmerion locate-corpus (Join-Path $scratch "corpus.json") --query-file examples/fixtures/corpus_query.json --limit 4
& $py -B -m tekmerion verify-batch (Join-Path $scratch "corpus.json") examples/fixtures/citations_all_valid.json
$report = Join-Path $scratch "report.json"
& $py -B -m tekmerion export-report (Join-Path $scratch "corpus.json") --query-file examples/fixtures/corpus_query.json --limit 4 --output $report
& $py -B -m tekmerion replay-report $report (Join-Path $scratch "corpus.json") --query-file examples/fixtures/corpus_query.json
```

This example should report snapshot
`a15bf6dd17e918dfe30493278b9fc3d3c30a62fe3d233ef59c29119b77a31fd3`,
four returned hits with truncation and the last hit at ordinal 1 `[1,3)`, three
exact batch matches, and a matching report replay. The runnable demo
`examples/build_corpus_demo.py <new-scratch-directory>` writes only inside a new
explicit scratch directory. See
[ADR 0012](docs/decisions/0012-local-corpus-import.md).

## Citation offset drift between versions

Check whether a source-verified quotation keeps its offsets in another version
of the same document:

```powershell
python -m tekmerion check-drift examples/fixtures/corpus.json examples/fixtures/drift_a_v1.json --source-ordinal 0 --target-ordinal 1 --expected-snapshot a15bf6dd17e918dfe30493278b9fc3d3c30a62fe3d233ef59c29119b77a31fd3
```

The fixture citation verifies at `[0,2)` in A v1 and moves to `[1,3)` in A v2.
Using the second citation from `citations_all_valid.json` in the reverse
direction reports `ambiguous` with the first two verified target spans `[0,2)`
and `[1,3)` because A v1 contains overlapping `aa` occurrences. Outcomes are
`unchanged`, `moved`, `ambiguous`, and `absent`; at most two target matches are
consumed and displayed, with a lower-bound indicator for multiple matches. The
command exits 0 only for unchanged, 1 for drift or source verification failure,
and 2 for invalid input with empty stdout. It never rewrites a citation or
assigns semantic support. See
[ADR 0013](docs/decisions/0013-citation-offset-drift.md).

## Batch citation drift against one target revision

Audit a supplied citation batch whose items share one source ordinal against
one explicitly selected target revision:

```powershell
python -m tekmerion check-drift-batch examples/fixtures/corpus.json examples/fixtures/citations_mixed.json --target-ordinal 1
```

The mixed fixture has six items all tied to ordinal 0. Against A v2 (ordinal 1)
it reports one `moved` quote from `[0,2)` to `[1,3)` and five source failures,
with zero `absent`, and exits 1. Source failures preserve their exact status
and reason, skip target search, and return null drift. The paired fixture
returns one each of `unchanged`, `moved`, `ambiguous`, and `absent`; the
all-unchanged fixture (with duplicate items) exits 0. Mixed source ordinals
such as the current all-valid fixture are invalid for this new command only;
`verify-batch` still supports mixed sources. Results contain safe ordinals,
statuses/reasons, drift flags, and at most two verified spans, with counts for
all five categories summing to total. No text, quotes, citation IDs, labels,
paths, or metadata are emitted. See
[ADR 0014](docs/decisions/0014-batch-citation-drift-audit.md).

## Verifying spans given in explicit offset units

Check a supplied literal query at a span expressed in code points, UTF-8
bytes, or UTF-16 code units:

```powershell
python -m tekmerion verify-span examples/fixtures/offset_document.json --query-file examples/fixtures/offset_query.json --unit utf8-byte --start 10 --end 20
```

The fixture text is `A😀e\u0301\r\nҚазақ`; the query is `Қазақ`. Codepoint
`6..11`, UTF-8 byte `10..20`, and UTF-16 unit `7..12` all verify the same
quote and report identical canonical bounds. Offsets are zero-based with an
exclusive end. Conversion never guesses units, rounds a boundary, normalizes
text, changes newlines, adds/removes a BOM, or treats grapheme clusters as
units; split-character boundaries are invalid. A changed query at valid
bounds returns `QUOTE_MISMATCH` with exit 1. Invalid conversions or input exit
2 with empty stdout and a safe error on stderr. Results contain only status,
reason, canonical offset convention, document content hash, and that span's
bounds in all three units. This checks the current local document; use
`verify` for previously recorded version/hash claims. See
[ADR 0015](docs/decisions/0015-explicit-offset-units.md).

## Verifying an external citation bound to source identity

Check a strict versioned `tekmerion.external_citation` envelope against one
supplied local document:

```powershell
python -m tekmerion verify-external examples/fixtures/offset_document.json examples/fixtures/external_utf16.json
```

The citation object requires `document_id`, `document_version`, `document_hash`,
`quote`, `unit`, `start`, and `end`; the caller's ID, version, hash, and quote
are preserved and the hash is bound to that source version. After structure
validation, identity is checked before offset conversion: wrong ID returns
`DOCUMENT_NOT_FOUND`, while wrong hash or version returns `VERSION_MISMATCH`
with no converted bounds. Only matching identity is converted with
`convert_offset_span`; split-character boundaries fail safely. The fixture
quote `Қазақ` at UTF-16 unit `7..12` verifies exactly and reports code-point
`6..11`, UTF-8 byte `10..20`, and UTF-16 unit `7..12`. A changed quote at valid
bounds returns `QUOTE_MISMATCH`; invalid input exits 2 with empty stdout and a
safe error. Results omit source text, quote and labels and are limited to
status/reason, unit, document hash, and successful three-unit bounds. This is
not semantic support or factual truth. See
[ADR 0016](docs/decisions/0016-external-version-bound-citations.md).

## Claims, evidence, and abstention

```python
from tekmerion import (
    AbstentionEvaluator,
    AbstentionPolicy,
    Citation,
    Claim,
    Document,
    Evidence,
    EvidenceRelationship,
)

document = Document(
    document_id="example-001",
    text="Water freezes at 0°C under standard conditions.",
)
citation = Citation(
    document_id=document.document_id,
    document_hash=document.content_hash,
    start=0,
    end=19,
    quote="Water freezes at 0°",
)
claim = Claim(
    claim_id="claim-001",
    text="Water freezes at zero degrees Celsius under standard conditions.",
)
evidence = Evidence(
    evidence_id="evidence-001",
    claim_id=claim.claim_id,
    citation=citation,
    relationship=EvidenceRelationship.NOT_EVALUATED,
)

decision = AbstentionEvaluator().evaluate(
    claim=claim,
    evidence=[evidence],
    documents={document.document_id: document},
    policy=AbstentionPolicy(require_semantic_assessment=True),
)

print(decision.action.value)  # ABSTAIN
print([reason.code for reason in decision.reasons])
```

The exact quote passes deterministic checks, but the default relationship is
`NOT_EVALUATED`. A policy that requires semantic assessment therefore withholds
the response. A policy that does not require semantic assessment can proceed
after citation checks; that is a policy decision, not a semantic judgment.

Policy requirements include:

- citations are present;
- the document can be found;
- the expected version/hash matches;
- the citation is exact;
- semantic relationships have been assessed (optional);
- support/contradiction counts meet configured thresholds (used when semantic
  assessment is required).

Abstention is not proof that a claim is false. It means the selected policy's
requirements were not satisfied. Evidence relationships other than
`NOT_EVALUATED` require a non-empty `relationship_source` identifying the human
or procedure that supplied them. Tekmerion does not verify that label's
correctness.

## Evaluation

The synthetic multilingual benchmark includes exact English, Russian, Kazakh,
mixed-language punctuation, combining-character and repeated-quotation cases,
plus intentionally invalid citations.

Windows (PowerShell):

```powershell
python -m tekmerion evaluate .\datasets\synthetic\citation_benchmark.json
```

Linux/macOS (POSIX shell, forward-slash path):

```bash
python -m tekmerion evaluate datasets/synthetic/citation_benchmark.json
```

The report includes:

- total cases, accepted cases, and rejected cases;
- exact-match successes, expected-rejection successes;
- unexpected acceptances and unexpected rejections;
- precision and recall for "acceptance" meaning `EXACT_MATCH`;
- status matches and mismatches against the explicit expected status;
- the same counts per category;
- every case result.

Precision is `TP / (TP + FP)` and recall is `TP / (TP + FN)`. If the denominator
is zero, the metric is reported as `null` rather than as zero. This happens, for
example, in a category containing only expected rejections: no positive
predictions exist, so precision is undefined as well as redundant.

The benchmark tests implementation behavior on synthetic inputs. It is not an
independent real-world accuracy measurement, a factual-truth benchmark, or
evidence of semantic support accuracy. No external benchmark result is claimed.

See [docs/verification_semantics.md](docs/verification_semantics.md) for the
full status, policy, and metric contract.

## Provider independence and extension points

- The core requires no OpenAI, DeepSeek, Anthropic, or other provider key.
- Deterministic verification works offline.
- `Evidence.relationship` and `relationship_source` are the explicit boundary
  where human annotation, a future semantic adapter, or another documented
  procedure supplies semantic labels.
- Retrieval systems and vector databases may later supply documents and
  citations; they are not required by this core.
- Future semantic evaluators belong behind optional adapters and must not be
  mixed into deterministic status results. A semantic similarity score must
  never be presented as proof of truth.

The source URL fields in Document are metadata. Tekmerion never fetches URLs.

## Security limitations

- JSON is parsed with duplicate-key and non-finite-number rejection, including
  overflow float literals; no code is executed during deserialization.
- The CLI enforces a default 16 MiB JSON-file limit.
- Document text is treated as data, never as instructions to an agent.
- Source documents can contain prompt-injection text. Future LLM adapters must
  isolate and label that content and must not let it alter verification rules.
- Tekmerion does not establish source authenticity, detect plagiarism, or verify
  that a publication exists.
- Very large inputs passed directly through the Python API are the caller's
  resource-management responsibility.
- Chunk records contain original-text slices and must be protected like the
  source document. Chunk-mapping errors and the example output do not echo
  source passages.

See [docs/threat_model.md](docs/threat_model.md) for the full threat model.

Additional design records:

- [docs/architecture.md](docs/architecture.md)
- [docs/verification_semantics.md](docs/verification_semantics.md)
- [docs/roadmap.md](docs/roadmap.md)
- [docs/dependencies.md](docs/dependencies.md)
- [docs/decisions](docs/decisions)

## Repository layout

```text
tekmerion/
  src/tekmerion/        # library and CLI
  tests/                # unit, integration, regression
  examples/             # runnable examples and CLI fixtures
  datasets/synthetic/   # generated multilingual benchmark
  docs/                 # architecture, semantics, threat model, roadmap, ADRs
  dev/                  # validation summary and generator
```

## Development checks

Windows (PowerShell):

```powershell
python -m pytest
python -m ruff check .
python -m ruff format --check .
python -m mypy src
python -m build
```

Linux/macOS (POSIX shell, with `.venv` active):

```bash
python -m pytest
python -m ruff check .
python -m ruff format --check .
python -m mypy src
python -m build
```

See the [local validation summary](dev/VALIDATION_REPORT.md) and [GitHub Actions runs](https://github.com/yermukhamed0777/tekmerion/actions).

## Contributing, security, and conduct

- [CONTRIBUTING.md](CONTRIBUTING.md)
- [SECURITY.md](SECURITY.md)
- [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)
- [CHANGELOG.md](CHANGELOG.md)

## License

The source code is distributed under the [MIT License](LICENSE).

The synthetic dataset in `datasets/synthetic/` is dedicated to the public domain
under [CC0 1.0 Universal (CC0-1.0)](datasets/synthetic/LICENSE). It is authored
synthetic data, not an independent or real-world benchmark. Dataset and
third-party content licensing is separate from the code license.

## AI-assisted development

This foundation was written with AI assistance under human supervision. Model
outputs are not treated as evidence. Synthetic benchmark results describe this
implementation's behavior, not factual truth or real-world citation accuracy.
