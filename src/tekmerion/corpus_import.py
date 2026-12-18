"""Typed import of explicitly selected local UTF-8 text files into a corpus.

Only the regular local files listed by the caller are read, in order. Text is
decoded from the exact bytes as strict UTF-8 without newline conversion,
trimming, Unicode normalization, replacement, or BOM removal: a leading
U+FEFF is preserved as an ordinary code point at offset 0. Paths are never
stored as metadata, and no recursion, glob expansion, URL fetching, PDF
extraction, or metadata inference occurs.
"""

from __future__ import annotations

import glob
import os
import re
import stat
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from tekmerion.corpus import MAX_DOCUMENTS, MAX_TEXT_BYTES, DocumentCorpus
from tekmerion.documents.models import Document
from tekmerion.exceptions import RetrievalValidationError, SerializationError
from tekmerion.io.json_io import (
    DEFAULT_MAX_JSON_BYTES,
    corpus_from_bytes,
    corpus_to_bytes,
)

_READ_CHUNK_BYTES = 64 * 1024
_URL_SCHEME = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*):")

__all__ = [
    "CorpusBuildResult",
    "CorpusSource",
    "build_corpus",
    "write_corpus_file",
]


@dataclass(frozen=True)
class CorpusSource:
    """One explicit (document_id, version_id, local path) import entry."""

    document_id: str
    version_id: str
    path: str | Path


@dataclass(frozen=True)
class CorpusBuildResult:
    """Safe summary of a built corpus without text, paths, or identities."""

    corpus: DocumentCorpus
    serialized_bytes: int

    @property
    def snapshot_id(self) -> str:
        return self.corpus.snapshot_id

    @property
    def document_count(self) -> int:
        return self.corpus.document_count

    @property
    def total_text_bytes(self) -> int:
        return self.corpus.total_text_bytes

    def to_dict(self) -> dict[str, object]:
        return {
            "snapshot_id": self.corpus.snapshot_id,
            "document_count": self.corpus.document_count,
            "total_text_bytes": self.corpus.total_text_bytes,
            "serialized_bytes": self.serialized_bytes,
        }


def _validated_limit(value: object, name: str, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= maximum:
        raise RetrievalValidationError(f"{name} must be an integer from 1 through {maximum}.")
    return value


def _coerce_source(entry: object) -> CorpusSource:
    if isinstance(entry, CorpusSource):
        return entry
    if isinstance(entry, tuple) and len(entry) == 3:
        document_id, version_id, path = entry
        return CorpusSource(document_id, version_id, path)
    raise RetrievalValidationError(
        "each source entry must be a CorpusSource or a three-item tuple."
    )


def _validated_identity(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RetrievalValidationError(f"{name} must be an explicit non-empty string.")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise RetrievalValidationError(f"{name} must be UTF-8 encodable.") from None
    return value


def _preflight_sources(sources: object) -> tuple[CorpusSource, ...]:
    if isinstance(sources, (str, bytes, Mapping, set, frozenset)) or not isinstance(
        sources,
        Iterable,
    ):
        raise RetrievalValidationError(
            "sources must be an ordered iterable of explicit document entries."
        )
    entries: list[CorpusSource] = []
    seen: set[tuple[str, str]] = set()
    for entry in sources:
        if len(entries) >= MAX_DOCUMENTS:
            raise RetrievalValidationError(
                f"at most {MAX_DOCUMENTS} documents may be imported at once."
            )
        source = _coerce_source(entry)
        document_id = _validated_identity(source.document_id, "document_id")
        version_id = _validated_identity(source.version_id, "version_id")
        key = (document_id, version_id)
        if key in seen:
            raise RetrievalValidationError(
                "sources contain a duplicate (document_id, version_id) pair."
            )
        seen.add(key)
        entries.append(CorpusSource(document_id, version_id, source.path))
    if not entries:
        raise RetrievalValidationError("at least one document entry is required.")
    return tuple(entries)


def _validated_local_path(value: object, *, name: str) -> str:
    if isinstance(value, str):
        path_text = value
    elif isinstance(value, os.PathLike):
        path_text = os.fspath(value)
        if not isinstance(path_text, str):
            raise RetrievalValidationError(f"{name} must be a local path string.")
    else:
        raise RetrievalValidationError(f"{name} must be a local path string.")
    if not path_text or "\x00" in path_text:
        raise RetrievalValidationError(f"{name} must be a non-empty local path.")
    if path_text.startswith("\\\\") or path_text.startswith("//"):
        raise RetrievalValidationError(f"{name} must be a local path, not a network path.")
    match = _URL_SCHEME.match(path_text)
    if match is not None and len(match.group(1)) != 1:
        raise RetrievalValidationError(f"{name} must be a local path, not a URL or URI.")
    if glob.has_magic(path_text):
        raise RetrievalValidationError(
            f"{name} must name one local file, not a glob expansion request."
        )
    return path_text


def _read_source_text(
    path_text: str,
    *,
    index: int,
    remaining_bytes: int,
    text_limit: int,
) -> tuple[str, int]:
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path_text, flags)
    except (OSError, ValueError):
        raise RetrievalValidationError(
            f"sources[{index}] is not a readable regular local file."
        ) from None
    chunks: list[bytes] = []
    total = 0
    try:
        try:
            info = os.fstat(fd)
        except OSError:
            raise RetrievalValidationError(
                f"sources[{index}] is not a readable regular local file."
            ) from None
        if not stat.S_ISREG(info.st_mode):
            raise RetrievalValidationError(f"sources[{index}] must be a regular local file.")
        read_limit = remaining_bytes + 1
        try:
            with os.fdopen(fd, "rb") as handle:
                fd = -1
                while total < read_limit:
                    chunk = handle.read(min(_READ_CHUNK_BYTES, read_limit - total))
                    if not chunk:
                        break
                    chunks.append(chunk)
                    total += len(chunk)
        except OSError:
            raise RetrievalValidationError(f"sources[{index}] could not be read.") from None
    finally:
        if fd != -1:
            os.close(fd)
    if total > remaining_bytes:
        raise RetrievalValidationError(
            f"imported source text exceeds the limit of {text_limit} UTF-8 bytes."
        )
    raw = b"".join(chunks)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise RetrievalValidationError(f"sources[{index}] is not valid UTF-8 text.") from None
    return text, len(raw)


def _build_corpus_bytes(
    sources: object,
    *,
    max_text_bytes: int,
    max_json_bytes: int,
) -> tuple[DocumentCorpus, bytes]:
    entries = _preflight_sources(sources)
    path_texts = [
        _validated_local_path(source.path, name=f"sources[{index}].path")
        for index, source in enumerate(entries)
    ]
    documents: list[Document] = []
    remaining = max_text_bytes
    for index, (source, path_text) in enumerate(zip(entries, path_texts, strict=True)):
        text, byte_count = _read_source_text(
            path_text,
            index=index,
            remaining_bytes=remaining,
            text_limit=max_text_bytes,
        )
        remaining -= byte_count
        documents.append(
            Document(
                document_id=source.document_id,
                text=text,
                version_id=source.version_id,
            )
        )
    corpus = DocumentCorpus(documents)
    data = corpus_to_bytes(corpus, max_bytes=max_json_bytes)
    try:
        reloaded = corpus_from_bytes(data, max_bytes=max_json_bytes)
    except (SerializationError, ValueError, UnicodeError):
        raise SerializationError("serialized corpus failed reload verification.") from None
    if reloaded.snapshot_id != corpus.snapshot_id or reloaded.documents != corpus.documents:
        raise SerializationError("serialized corpus failed reload verification.")
    return corpus, data


def _write_new_corpus_file(path_text: str, data: bytes) -> None:
    flags = (
        os.O_WRONLY
        | os.O_CREAT
        | os.O_EXCL
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_NONBLOCK", 0)
    )
    try:
        fd = os.open(path_text, flags, 0o666)
    except FileExistsError:
        raise RetrievalValidationError(
            "output path already exists; refusing to overwrite it."
        ) from None
    except OSError:
        raise RetrievalValidationError("output path must be a new writable local file.") from None
    try:
        try:
            info = os.fstat(fd)
        except OSError:
            raise RetrievalValidationError(
                "output path must be a new writable local file."
            ) from None
        if not stat.S_ISREG(info.st_mode):
            raise RetrievalValidationError("output path must be a new regular local file.")
        try:
            with os.fdopen(fd, "wb") as handle:
                fd = -1
                handle.write(data)
        except OSError:
            raise RetrievalValidationError(
                "output path must be a new writable local file."
            ) from None
    finally:
        if fd != -1:
            os.close(fd)


def build_corpus(
    sources: Iterable[CorpusSource | tuple[str, str, str | Path]],
    *,
    max_text_bytes: int = MAX_TEXT_BYTES,
    max_json_bytes: int = DEFAULT_MAX_JSON_BYTES,
) -> CorpusBuildResult:
    """Read, validate, serialize, and reload-verify an ordered local corpus."""
    text_limit = _validated_limit(max_text_bytes, "max_text_bytes", MAX_TEXT_BYTES)
    json_limit = _validated_limit(max_json_bytes, "max_json_bytes", DEFAULT_MAX_JSON_BYTES)
    corpus, data = _build_corpus_bytes(
        sources,
        max_text_bytes=text_limit,
        max_json_bytes=json_limit,
    )
    return CorpusBuildResult(corpus=corpus, serialized_bytes=len(data))


def write_corpus_file(
    sources: Iterable[CorpusSource | tuple[str, str, str | Path]],
    output_path: str | Path,
    *,
    max_text_bytes: int = MAX_TEXT_BYTES,
    max_json_bytes: int = DEFAULT_MAX_JSON_BYTES,
) -> CorpusBuildResult:
    """Build a corpus and create one new output file exclusively."""
    output_text = _validated_local_path(output_path, name="output_path")
    text_limit = _validated_limit(max_text_bytes, "max_text_bytes", MAX_TEXT_BYTES)
    json_limit = _validated_limit(max_json_bytes, "max_json_bytes", DEFAULT_MAX_JSON_BYTES)
    corpus, data = _build_corpus_bytes(
        sources,
        max_text_bytes=text_limit,
        max_json_bytes=json_limit,
    )
    _write_new_corpus_file(output_text, data)
    return CorpusBuildResult(corpus=corpus, serialized_bytes=len(data))
