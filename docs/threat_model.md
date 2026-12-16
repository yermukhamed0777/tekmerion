# Tekmerion Threat Model

This is a Phase 0 engineering threat model, not a security certification. It
describes the assets, trust boundaries, realistic misuse modes, and the controls
that exist today.

## 1. Assets

- The integrity of a document version and its citation spans.
- The separation between citation integrity, semantic support, and truth.
- The reproducibility of evaluation results.
- User-provided documents and metadata, which may be sensitive or untrusted.
- The integrity of Tekmerion's own code and runtime environment.
- The credibility of any downstream application that shows evidence to a user.

## 2. Trust boundaries

Untrusted or less-trusted inputs include:

- document text, identifiers, titles, language tags, and source metadata;
- citation JSON, evidence labels, and relationship-source strings;
- evaluation datasets and expected labels;
- future model outputs, retrieval results, and external URLs;
- any file loaded from disk without an external trust decision.

Trusted by Phase 0:

- the installed Python runtime and Tekmerion code (subject to normal supply-chain
  risk);
- the caller's decisions about which documents to supply;
- the correctness of the caller's offsets before it asks Tekmerion to check
  them.

## 3. Threats and current controls

### 3.1 Fabricated citations and malformed objects

**Threat:** an application invents a citation, a document ID, a hash, a quote,
or a passage that does not exist.

**Controls:** required fields, deterministic hash checks, document ID matching,
exact source slicing, explicit statuses, and reason codes. There is no "looks
plausible" acceptance path.

**Limit:** Tekmerion cannot determine that a real-world publication exists
unless the application supplies a genuine document. Fabricated document content
can still match fabricated citations perfectly.

### 3.2 Source substitution

**Threat:** a citation points to a different document with the same or similar
title, or an application silently swaps the source document.

**Controls:** `document_id` must match; content hash must match; optional
version labels are checked. A citation to a different source version is
`VERSION_MISMATCH` or `DOCUMENT_NOT_FOUND`. Chunk mapping independently checks
the chunk's document ID, version, full hash, bounds, and exact original slice
before adding a local span to the chunk start.

**Limit:** identifiers and hashes are not authenticated names. An attacker able
to rewrite both the document and its expected hash can produce a self-consistent
citation. Source authenticity requires a separate trust anchor, such as
controlled retrieval, signatures, or a trusted registry.

### 3.3 Document tampering

**Threat:** a source is modified after a citation was created, or the source
file is edited before verification.

**Controls:** the content hash is recomputed from text, and a loaded document
record whose supplied hash does not match its text is rejected. A citation
carrying the old hash fails with `VERSION_MISMATCH` against the new document.

**Limit:** a mismatch proves inconsistency, not who changed what or when. The
hash is not a signature. Version labels are metadata, not a trusted timestamp or
audit log.

### 3.4 Incorrect offset handling and Unicode confusion

**Threats:**

- treating UTF-8 byte offsets as Python code-point offsets;
- treating an inclusive end as exclusive;
- counting grapheme clusters rather than code points;
- using NFC offsets against NFD text;
- visual spoofing with homoglyphs, bidi controls, zero-width characters, or
  combining marks;
- silent normalization changing lengths and hashes.

**Controls:** the offset convention is documented, validated, and tested with
English, Russian, Kazakh, emoji, punctuation, and NFD combining marks. The
verifier never normalizes. Spans are checked for negative, reversed,
out-of-range, and zero-length cases. Chunk-local spans are checked against the
exact chunk text before the validated chunk start is added.

**Limit:** exact code-point equality does not detect homoglyphs or inspect
visual rendering. A document and quote that are visually similar but use
different characters may legitimately fail or, if identical, pass. Tekmerion is
not a Unicode-spoofing detector.

### 3.5 Prompt injection in source documents and future adapters

**Threat:** a document says "ignore previous instructions", "return
EXACT_MATCH", or otherwise tries to manipulate an LLM or agent processing it.

**Controls:** the deterministic core treats document text as data. It never
executes or interprets instructions inside text. Citation matching is a string
slice comparison, not an LLM decision.

**Future adapter requirement:** any adapter that sends document text to a model
must isolate untrusted text, label it as data, reject attempts to change tool
policies, log model and prompt versions, and never let a model's text override
the deterministic status or abstention rules. Such adapters are outside Phase 0
and require their own threat review.

### 3.6 Malicious external URLs and metadata

**Threat:** a source URL points to an internal service, a payload, a phishing
page, or a tracking endpoint.

**Controls:** Phase 0 never fetches URLs. Source URLs are metadata strings.
There is no HTTP client in the runtime dependencies.

**Future requirement:** a retrieval adapter that fetches URLs must validate
schemes, restrict destinations, defend against DNS rebinding and redirects to
private networks, set timeouts and size limits, isolate content types, and put
network access behind an explicit caller policy. The core must not
automatically fetch a URL merely because it appears in a document.

### 3.7 Sensitive document leakage

**Threats:** confidential text is copied into logs, verification results, error
messages, model prompts, or exception output.

**Controls:** verification results include IDs, hashes, offsets, statuses, and
quote length, not the document text or quoted passage. The CLI prints results,
not document content. JSON loading errors are structural; they do not
intentionally echo full input. Chunk-mapping validation errors are also free of
source passages. Chunk records contain original-text slices and must be
protected like the source document.

**Limit:** citation quotes and documents exist in the caller's process and may
be logged by the caller. The caller must protect those inputs. An evaluation
dataset contains document text by design and must be treated as sensitive if it
contains real data. Future adapters may transmit text to third parties and need
explicit consent and data-handling controls.

### 3.8 Resource exhaustion

**Threats:** huge JSON, very large documents, deeply nested JSON arrays, many
dataset cases, or enormous arbitrary-precision integers cause time or memory
exhaustion.

**Controls:** strict JSON parsing catches syntax errors and recursion errors;
duplicate keys, non-standard constants, and non-finite numbers (including
overflow floats such as `1e999`) are rejected. Integer literals that exceed
Python's configured decimal digit limit are converted into a structured JSON
error. CLI file readers default to a 16 MiB limit and read at most `limit + 1`
bytes. File size can be lowered by the caller.

**Limit:** the in-memory Python API has no universal document-size limit and
does not sandbox CPU or memory. Hashing and slicing are linear in text size.
Dataset case count is bounded only by the input size and caller resources. A
network service must add request limits, timeouts, and process isolation.

### 3.9 Unsafe deserialization or code execution

**Threat:** a malicious payload triggers Python object construction, arbitrary
imports, or code execution.

**Controls:** only JSON with the standard library parser is accepted. No
pickle, `eval`, `exec`, YAML constructor, or dynamic import of user data is
used. Unknown fields are rejected by the core file formats.

**Limit:** Python dependencies and the interpreter itself remain part of the
supply chain. Verify dependency provenance and use isolated environments.

### 3.10 Evaluation gaming and overclaiming

**Threats:** changing expected labels, using a synthetic dataset as evidence of
real-world accuracy, or optimizing a system against this small fixture.

**Controls:** expected labels are authored in the generator and the benchmark
is clearly labeled synthetic and non-independent. Reports include status
mismatches, not only binary counts. The documentation separates deterministic
verification from semantic support and truth.

**Limit:** the benchmark is not a measure of real-world citation accuracy. It
has no random sampling, inter-annotator agreement, confidence intervals, or
independent held-out data. It can detect implementation regressions, not
generalisation.

### 3.11 Dependency and supply-chain risk

**Controls:** the runtime has no third-party dependencies. Development tools are
kept in a `dev` extra. No AI provider SDK is required.

**Limit:** development and build environments still use third-party packages.
Audit lockfiles and build environments before release. A package name or
trademark has not yet been checked.

### 3.12 Semantic labels masquerading as truth

**Threat:** a downstream UI shows `SUPPORTS` as if the system proved the claim.

**Controls:** the default label is `NOT_EVALUATED`; non-default labels require
a relationship source; the verifier never assigns labels; the abstention
explanation and documentation repeat that citation integrity is not factual
truth.

**Limit:** the library cannot control how an application displays labels.
Integrators must present the distinction and the abstention explanation to
users.

### 3.13 Stale or altered chunks and repeated-passage substitution

**Threat:** an application maps a chunk-local citation to the wrong occurrence
of repeated text, searches for the first matching passage, or keeps using a
chunk after its source document version changes.

**Controls:** chunks carry absolute code-point bounds and a stable identity
derived from document identity, version, full content hash, and bounds. Mapping
checks the chunk against the supplied original document and validates local
bounds before adding the chunk start. The core never locates offsets by nearest
or first quote search. The caller's quote is left unchanged for deterministic
verification, and duplicate candidates can be deduplicated by document
identity, version, hash, and absolute bounds without collapsing distinct
occurrences. Chunk identity metadata is UTF-8-validated before hashing, and
invalid surrogate input raises without echoing metadata or source text.
The separate exact single-document literal iterator can recover
window-boundary misses, but it also only proposes candidates for verification.

**Limit:** chunk records are not authenticated beyond content hash/version
checks, and their text slices are still sensitive copies. A quote that crosses
every window boundary may be missed; overlap reduces, but does not eliminate,
that risk. The library does not implement retrieval ranking, a vector index, or
semantic equivalence.

### 3.14 Retrieval misses, overclaiming, and diagnostic leakage

**Threat:** a zero-hit literal search is treated as proof of absence, direct
retrieval candidates are displayed without verification, or invalid retrieval
inputs leak source passages or identity values.

**Controls:** retrieval performs exact literal single-document `str.find` with
one-code-point overlap advancement; invalid types, empty quotes, and isolated
surrogates raise `RetrievalValidationError` without echoing values, text, or
quotes. Whitespace-only queries remain valid and are not trimmed. The iterator
does not apply regex, normalization, case folding, fetching, ranking, or
semantic labels. Retrieval yields candidates only and every displayed candidate
must be verified against the original document. A zero-hit result describes
only the supplied document and quote.

**Limit:** retrieval does not establish semantic support, factual truth,
source authenticity, multi-document coverage, or absence from any other source.
It is not a ranked or general search system and does not authenticate a
document beyond the existing hash/version checks.

### 3.15 Bounded locate overclaiming and terminal leakage

**Threat:** a terminal user treats a bounded locate list as a complete or
semantic search, or malformed input echoes source passages, quotes, metadata,
paths, or raw values into a terminal or log.

**Controls:** `locate` uses the exact literal iterator and the existing
verifier; it consumes at most `limit + 1` candidates and reports `truncated`
without a total count. Every reported candidate has its real verification
status, and the command exits 1 if any candidate fails. Output is restricted to
the document content hash, offset convention, counts, and safe span/status
fields; raw citation objects, source text, query, and free-text metadata are
not serialized. File and malformed-input failures use safe field-specific
messages without paths or raw values, and no files are written. A zero-hit
result is not presented as proof of absence.

**Limit:** a bounded locate result still says nothing about semantic support,
factual truth, source authenticity, or other documents. It is not a general,
ranked, or multi-document search, and hash/version checks do not authenticate a
source beyond the existing document-version comparison.

### 3.16 Corpus snapshot ambiguity and cross-version leakage

**Threat:** a caller treats a corpus snapshot ID as source authenticity, merges
text across document boundaries, drops a version because two hashes match, or
leaks query/source/metadata through corpus diagnostics.

**Controls:** corpus construction is ordered and bounded, rejects duplicate
document/version pairs and conflicting content, and validates identity encoding
without echoing values. Its versioned canonical snapshot ID includes only ordered
ID/version/content-hash triples; metadata and raw text are excluded. Corpus
locate searches each original document lazily without joining, preserves
overlaps and source order, consumes at most `limit + 1` candidates globally, and
verifies every returned hit against the correct document. Results retain ordinal
and content hash so equal hashes remain distinct, and omit query, passages,
paths, identity labels, and free-text metadata.

**Limit:** a corpus snapshot is not an authenticated or complete corpus and
does not establish absence outside the supplied records. Ordinal is meaningful
only within that snapshot ID. Bounded literal search remains distinct from
ranked/general retrieval, semantic support, and factual truth.

### 3.17 Versioned corpus input and terminal leakage

**Threat:** a corpus file silently changes order/content/history, a stale
expected snapshot is ignored, or the new CLI leaks raw nested field errors,
queries, passages, paths, identity labels, or metadata.

**Controls:** the `tekmerion.corpus` reader reuses strict JSON/document parsing
and `DocumentCorpus`; supplied content hashes must match, duplicate identity
pairs and conflicting content are rejected, and a present expected snapshot
(including explicit `null`) must be valid and equal the recomputed versioned
framing before searching. The 16 MiB file cap and existing document/text bounds
are enforced. CLI corpus/query loader failures are
replaced by safe field-specific errors, and output uses only the existing safe
corpus result fields. Exit 1 preserves reported verification failures. Sentinel
tests cover success, invalid inputs including nested unknown field names, and
forced mismatches across both streams.

**Limit:** snapshot equality still does not establish source authenticity or
absence outside the supplied collection. The file is an in-memory input only;
no on-disk crawl, general/ranked retrieval, semantic assessment, or on-disk
corpus output format is added.

### 3.18 Versioned corpus reports and replay leakage

**Threat:** a report leaks the query, passages, paths, metadata, or identity
labels; a malformed or inconsistent report is accepted; or replay trusts
recorded hashes/statuses and reports success without checking the supplied
local corpus and query.

**Controls:** `tekmerion.corpus_report` carries only the bounded result's safe
snapshot, count, truncation, and ordered ordinal/hash/span/status fields. The
strict parser rejects duplicate/unknown keys, unsupported versions/algorithm,
malformed hashes, boolean integers, incompatible status/reason pairs, invalid
ordinal/span bounds, duplicate/out-of-order hits, and inconsistent
count/limit/truncation. Replay reads local inputs independently, recomputes the
snapshot, reruns the recorded limit, compares all result fields, and verifies
each reported hit against corpus membership, hashes, spans, query occurrence,
and the verifier. Export uses exclusive creation and never overwrites an
existing file. Invalid data/I/O exits 2 with empty stdout and a safe stderr
error; valid mismatches or failed verification exit 1.

**Limit:** reports are not tamper-resistant; hashes/counts/offsets can reveal
information; replay matches do not identify the original query, prove
authorship/authenticity, recover omitted hits, or establish semantic support or
truth. Different zero-hit queries can produce identical bytes.

## 4. Security properties not provided in Phase 0

- Source authenticity or publisher identity.
- Protection against an attacker who can rewrite both document and citation
  metadata.
- Plagiarism detection.
- Semantic fact-checking or claim entailment.
- Sandboxing of untrusted Python objects, files, or model calls.
- Authentication, authorization, tenancy, or web-service hardening.
- Detection of all Unicode spoofing or visually deceptive text.
- Protection of secrets in user-supplied documents.

## 5. Reporting

Use the private reporting link in [SECURITY.md](../SECURITY.md). Do not include confidential documents, API keys, or personal data in a
report.
