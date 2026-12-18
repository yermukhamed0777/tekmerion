# ADR 0012: Explicit local-text corpus import

## Status

Accepted for TEK-016Q/R.

## Context

Users need to search their own UTF-8 text without hand-authoring document
hashes, identity metadata, or corpus JSON. The importer must read only
explicitly listed local files, preserve exact source text, stay within the
existing corpus and JSON limits, and never write or overwrite anything on
validation failure.

## Decision

`tekmerion.corpus_import` provides typed `CorpusSource` entries
`(document_id, version_id, path)`, `build_corpus`, `write_corpus_file`, and the
safe `CorpusBuildResult` summary. `tekmerion build-corpus` exposes repeatable
`--document ID VERSION PATH` entries and a required `--output`.

Sources are an ordered 1–128-entry sequence. Explicit UTF-8 identity and
version strings are required and duplicate identity/version pairs are rejected
before reading. Only lexical local paths naming regular files are accepted;
globs, URLs/URI schemes, UNC/network prefixes, NUL, directories, devices, and
other special files are rejected. Input files are opened with nonblocking
flags where the platform provides them and `fstat` must report a regular file
before any read, so special files such as FIFOs cannot block the import.
Paths are never stored as metadata, and no recursion, glob expansion, URL
fetching, PDF extraction, or identity/version inference occurs.

Files are read in bounded binary chunks against the aggregate 16 MiB
UTF-8 source-text budget and decoded as strict UTF-8. CRLF, LF, tabs,
whitespace, empty text, combining marks, and a leading U+FEFF are preserved
exactly; a leading UTF-8 BOM becomes text at code-point offset 0 and is
included in hashing. The serialized `tekmerion.corpus` envelope is independently
limited to 16 MiB including JSON structure/escaping overhead. It contains
ordered document payloads, computed content hashes, and the expected snapshot
ID, and is reloaded through the strict corpus loader to verify texts,
identities, hashes, order, and snapshot before output is created.

Output requires an explicit new path. It is opened with exclusive creation,
and the opened handle must be a regular file before writing. Existing files,
including input paths and special devices, are never overwritten or written.
Validation failures create nothing. The output contains the entire original
text and identifiers; it is not a safe summary. CLI output is a safe summary,
and terminal error messages never echo text, paths, identities, metadata, or
raw exception values.

## Consequences

The output is intended for local corpus search, not for publication. Hashes and
snapshots remain integrity metadata, not source authenticity. The importer
does not repair invalid UTF-8, convert newlines, normalize text, extract PDFs,
or assess semantic truth. BOM and newline preservation intentionally affect
hashes and offsets.
