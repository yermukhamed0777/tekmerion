"""Tests for deterministic document chunks and reversible span mapping."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, replace

import pytest

from tekmerion import (
    ChunkValidationError,
    CitationVerifier,
    Document,
    DocumentChunk,
    VerificationStatus,
    chunk_document,
    map_chunk_span,
    verify_citation,
)

MULTILINGUAL_TEXT = " Қазақ тілі\r\nПривет, әлем! 😀 Cafe\u0301 "
SHORT_TEXT = "abcdefghij"
HIGH_SURROGATE = "\ud800"
LOW_SURROGATE = "\udc00"


def sample_document(
    text: str = MULTILINGUAL_TEXT,
    *,
    document_id: str = "doc-1",
    version_id: str = "v1",
) -> Document:
    return Document(
        document_id=document_id,
        text=text,
        version_id=version_id,
    )


def test_chunk_identity_is_stable_and_metadata_dependent() -> None:
    document = sample_document()
    first = chunk_document(document, 7, 3)
    second = chunk_document(document, 7, 3)
    assert [chunk.chunk_id for chunk in first] == [chunk.chunk_id for chunk in second]
    assert all(chunk.chunk_id.startswith("chunk-") for chunk in first)
    assert all(len(chunk.chunk_id) == len("chunk-") + 64 for chunk in first)
    assert len({chunk.chunk_id for chunk in first}) == len(first)

    other_document_id = chunk_document(
        sample_document(document_id="doc-2"),
        7,
        3,
    )
    assert {chunk.chunk_id for chunk in first}.isdisjoint(
        chunk.chunk_id for chunk in other_document_id
    )

    other_version = chunk_document(
        sample_document(version_id="v2"),
        7,
        3,
    )
    assert {chunk.chunk_id for chunk in first}.isdisjoint(chunk.chunk_id for chunk in other_version)

    other_content = chunk_document(
        sample_document(MULTILINGUAL_TEXT + " changed"),
        7,
        3,
    )
    assert {chunk.chunk_id for chunk in first}.isdisjoint(chunk.chunk_id for chunk in other_content)


def test_non_ascii_chunk_identity_is_pinned() -> None:
    document = Document(
        document_id="док-1",
        version_id="версия-1",
        text="abc",
    )
    chunk = chunk_document(document, size=2)[0]
    assert chunk.document_id == "док-1"
    assert chunk.version_id == "версия-1"
    assert chunk.document_id.encode() == "док-1".encode()
    assert chunk.version_id.encode() == "версия-1".encode()
    assert (
        chunk.chunk_id == "chunk-ac9a9c825756e8c69968083c9c13655e458ff7bd3fd7bf62f44ba7daa15b592f"
    )


@pytest.mark.parametrize("field", ["document_id", "version_id"])
@pytest.mark.parametrize(
    "surrogate",
    [HIGH_SURROGATE, LOW_SURROGATE],
    ids=["high", "low"],
)
def test_document_chunk_rejects_unencodable_identity(
    field: str,
    surrogate: str,
) -> None:
    identity = f"id-{surrogate}-IDMARKER"
    text = "abc-TEXTMARKER"
    document = Document(
        document_id="d",
        version_id="v1",
        text=text,
    )
    fields: dict[str, object] = {
        "document_id": document.document_id,
        "version_id": document.version_id,
        "content_hash": document.content_hash,
        "start": 0,
        "end": len(text),
        "text": text,
    }
    fields[field] = identity
    with pytest.raises(ChunkValidationError) as excinfo:
        DocumentChunk(**fields)  # type: ignore[arg-type]
    message = str(excinfo.value)
    assert identity not in message
    assert "IDMARKER" not in message
    assert "TEXTMARKER" not in message


@pytest.mark.parametrize("field", ["document_id", "version_id"])
@pytest.mark.parametrize(
    "surrogate",
    [HIGH_SURROGATE, LOW_SURROGATE],
    ids=["high", "low"],
)
def test_chunk_document_rejects_unencodable_identity(
    field: str,
    surrogate: str,
) -> None:
    identity = f"id-{surrogate}-IDMARKER"
    text = "abc-TEXTMARKER"
    fields: dict[str, object] = {
        "document_id": "d",
        "version_id": "v1",
        "text": text,
    }
    fields[field] = identity
    document = Document(**fields)  # type: ignore[arg-type]
    with pytest.raises(ChunkValidationError) as excinfo:
        chunk_document(document, size=2)
    message = str(excinfo.value)
    assert identity not in message
    assert "IDMARKER" not in message
    assert "TEXTMARKER" not in message


def test_document_chunk_is_immutable() -> None:
    chunk = chunk_document(sample_document(), 5, 2)[0]
    with pytest.raises(FrozenInstanceError):
        chunk.text = "changed"  # type: ignore[misc]


def test_empty_document_yields_no_chunks() -> None:
    document = sample_document("")
    assert chunk_document(document, 1) == ()
    assert chunk_document(document, 10, 9) == ()


@pytest.mark.parametrize(
    ("text", "size", "overlap", "expected"),
    [
        ("abc", 1, 0, [(0, 1), (1, 2), (2, 3)]),
        ("abcde", 4, 3, [(0, 4), (1, 5)]),
        ("abcdefgh", 4, 0, [(0, 4), (4, 8)]),
        ("abcdefgh", 5, 0, [(0, 5), (5, 8)]),
        ("abcdefg", 4, 0, [(0, 4), (4, 7)]),
        ("abcdefgh", 4, 2, [(0, 4), (2, 6), (4, 8)]),
        ("ab", 5, 2, [(0, 2)]),
        ("abc", 2, 1, [(0, 2), (1, 3)]),
        ("abc", 5, 0, [(0, 3)]),
    ],
)
def test_fixed_window_boundaries_and_short_tails(
    text: str,
    size: int,
    overlap: int,
    expected: list[tuple[int, int]],
) -> None:
    chunks = chunk_document(sample_document(text), size, overlap)
    assert [(chunk.start, chunk.end) for chunk in chunks] == expected
    for chunk in chunks:
        assert chunk.text == text[chunk.start : chunk.end]
        assert len(chunk.text) == chunk.end - chunk.start
        assert chunk.text
    assert chunks[-1].end == len(text)
    assert all(chunk.end < len(text) for chunk in chunks[:-1])


def test_exhaustive_multilingual_windows_and_every_local_slice() -> None:
    document = sample_document()
    text = document.text
    text_length = len(text)
    for size in range(1, 9):
        for overlap in range(size):
            chunks = chunk_document(document, size, overlap)
            advance = size - overlap
            expected_starts = []
            start = 0
            while start < text_length:
                expected_starts.append(start)
                end = min(start + size, text_length)
                if end == text_length:
                    break
                start += advance

            assert chunks
            assert [chunk.start for chunk in chunks] == expected_starts
            assert chunks[0].start == 0
            assert chunks[-1].end == text_length
            assert all(chunk.end < text_length for chunk in chunks[:-1])
            assert all(0 < chunk.end - chunk.start <= size for chunk in chunks)
            assert all(chunk.text == text[chunk.start : chunk.end] for chunk in chunks)
            assert len({chunk.chunk_id for chunk in chunks}) == len(chunks)
            covered = [False] * text_length
            for chunk in chunks:
                for position in range(chunk.start, chunk.end):
                    covered[position] = True
            assert all(covered)
            if overlap == 0:
                assert "".join(chunk.text for chunk in chunks) == text

            for chunk in chunks:
                chunk_length = len(chunk.text)
                for local_start in range(chunk_length):
                    for local_end in range(local_start + 1, chunk_length + 1):
                        quote = chunk.text[local_start:local_end]
                        citation = map_chunk_span(
                            document,
                            chunk,
                            local_start=local_start,
                            local_end=local_end,
                            quote=quote,
                        )
                        assert citation.start == chunk.start + local_start
                        assert citation.end == chunk.start + local_end
                        assert citation.quote == quote
                        assert text[citation.start : citation.end] == quote


def test_repeated_passages_map_to_distinct_absolute_occurrences() -> None:
    text = "alpha and later alpha"
    document = sample_document(text)
    quote = "alpha"
    chunks = chunk_document(document, 10, 5)
    first_start = text.index(quote)
    second_start = text.rindex(quote)
    mapped: list[tuple[int, int]] = []
    for absolute_start in (first_start, second_start):
        absolute_end = absolute_start + len(quote)
        containing = [
            chunk for chunk in chunks if chunk.start <= absolute_start and absolute_end <= chunk.end
        ]
        assert containing
        chunk = containing[0]
        citation = map_chunk_span(
            document,
            chunk,
            local_start=absolute_start - chunk.start,
            local_end=absolute_end - chunk.start,
            quote=quote,
        )
        assert citation.start == absolute_start
        mapped.append((citation.start, citation.end))
    assert mapped[0] != mapped[1]
    assert len(set(mapped)) == 2


@pytest.mark.parametrize(
    ("size", "overlap"),
    [
        (0, 0),
        (-1, 0),
        (True, 0),
        (False, 0),
        (2.0, 0),
        ("2", 0),
        (None, 0),
        (4, -1),
        (4, 4),
        (4, 5),
        (4, True),
        (4, 2.0),
        (4, "1"),
        (4, None),
    ],
)
def test_invalid_window_parameters_are_rejected(
    size: object,
    overlap: object,
) -> None:
    with pytest.raises(ChunkValidationError):
        chunk_document(
            sample_document(),
            size,  # type: ignore[arg-type]
            overlap,  # type: ignore[arg-type]
        )


@pytest.mark.parametrize("document", [None, "not a document", 5])
def test_chunk_document_requires_document_type(document: object) -> None:
    with pytest.raises(TypeError):
        chunk_document(document, 4)  # type: ignore[arg-type]


def test_chunk_record_validates_fields_and_normalizes_hash() -> None:
    document = sample_document("abcdef")
    chunk = DocumentChunk(
        document_id=document.document_id,
        version_id=document.version_id,
        content_hash=document.content_hash.upper(),
        start=0,
        end=3,
        text="abc",
    )
    assert chunk.content_hash == document.content_hash
    assert chunk.chunk_id.startswith("chunk-")


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"document_id": ""}, "document_id"),
        ({"version_id": ""}, "version_id"),
        ({"content_hash": "abc"}, "content_hash"),
        ({"content_hash": None}, "content_hash"),
        ({"start": -1}, "start"),
        ({"start": True}, "start"),
        ({"end": True}, "end"),
        ({"start": 1, "end": 1}, "greater"),
        ({"start": 0, "end": 2, "text": "abcde"}, "text length"),
        ({"text": ""}, "text"),
        ({"text": 5}, "text"),
        ({"text": "ab\ud800"}, "UTF-8"),
    ],
)
def test_chunk_record_rejects_invalid_fields(
    kwargs: dict[str, object],
    message: str,
) -> None:
    defaults: dict[str, object] = {
        "document_id": "doc-1",
        "version_id": "v1",
        "content_hash": "a" * 64,
        "start": 0,
        "end": 3,
        "text": "abc",
    }
    defaults.update(kwargs)
    with pytest.raises(ChunkValidationError, match=message):
        DocumentChunk(**defaults)  # type: ignore[arg-type]


def test_valid_mapping_returns_absolute_citation() -> None:
    document = sample_document("abcdef")
    chunk = chunk_document(document, 4, 1)[1]
    local_start = 1
    local_end = 3
    citation = map_chunk_span(
        document,
        chunk,
        local_start=local_start,
        local_end=local_end,
        quote=chunk.text[local_start:local_end],
        citation_id="mapped-1",
    )
    assert citation.document_id == document.document_id
    assert citation.document_hash == document.content_hash
    assert citation.document_version == document.version_id
    assert citation.start == chunk.start + local_start
    assert citation.end == chunk.start + local_end
    assert citation.quote == chunk.text[local_start:local_end]
    assert citation.citation_id == "mapped-1"
    assert CitationVerifier().verify(document, citation).status is VerificationStatus.EXACT_MATCH


def test_mapping_never_replaces_a_mismatching_quote() -> None:
    document = sample_document("abcdef")
    chunk = chunk_document(document, 6, 0)[0]
    changed_quote = "not the source"
    citation = map_chunk_span(
        document,
        chunk,
        local_start=0,
        local_end=3,
        quote=changed_quote,
    )
    assert citation.quote == changed_quote
    assert citation.quote != document.text[0:3]
    result = verify_citation(document, citation)
    assert result.status is VerificationStatus.QUOTE_MISMATCH


@pytest.mark.parametrize(
    ("local_start", "local_end"),
    [
        (-1, 2),
        (0, -1),
        (2, 1),
        (0, 7),
        (2, 2),
        (True, 2),
        (0, "2"),
        (0, 2.0),
    ],
)
def test_invalid_local_spans_are_rejected_before_offset_addition(
    local_start: object,
    local_end: object,
) -> None:
    document = sample_document("abcdef")
    chunk = chunk_document(document, 6, 0)[0]
    with pytest.raises(ChunkValidationError):
        map_chunk_span(
            document,
            chunk,
            local_start=local_start,  # type: ignore[arg-type]
            local_end=local_end,  # type: ignore[arg-type]
            quote="ab",
        )


def test_mapping_rejects_non_string_quote() -> None:
    document = sample_document("abcdef")
    chunk = chunk_document(document, 6, 0)[0]
    with pytest.raises(ChunkValidationError, match="quote"):
        map_chunk_span(
            document,
            chunk,
            local_start=0,
            local_end=2,
            quote=5,  # type: ignore[arg-type]
        )


@pytest.mark.parametrize(
    ("document", "chunk"),
    [
        (None, None),
        ("not a document", None),
    ],
)
def test_mapping_requires_document_and_chunk_types(
    document: object,
    chunk: object,
) -> None:
    with pytest.raises(TypeError):
        map_chunk_span(
            document,  # type: ignore[arg-type]
            chunk,  # type: ignore[arg-type]
            local_start=0,
            local_end=1,
            quote="a",
        )


def test_mapping_requires_chunk_type() -> None:
    document = sample_document("abcdef")
    with pytest.raises(TypeError, match="chunk"):
        map_chunk_span(
            document,
            "not a chunk",  # type: ignore[arg-type]
            local_start=0,
            local_end=1,
            quote="a",
        )


def test_stale_and_altered_chunks_are_rejected() -> None:
    document = sample_document("abcdefghij")
    chunk = chunk_document(document, 5, 1)[1]

    other_document_id = sample_document("abcdefghij", document_id="doc-2")
    with pytest.raises(ChunkValidationError, match="document_id"):
        map_chunk_span(
            other_document_id,
            chunk,
            local_start=0,
            local_end=2,
            quote=chunk.text[0:2],
        )

    other_version = sample_document("abcdefghij", version_id="v2")
    with pytest.raises(ChunkValidationError, match="version_id"):
        map_chunk_span(
            other_version,
            chunk,
            local_start=0,
            local_end=2,
            quote=chunk.text[0:2],
        )

    other_content = sample_document("abcdefghij changed")
    with pytest.raises(ChunkValidationError, match="content_hash"):
        map_chunk_span(
            other_content,
            chunk,
            local_start=0,
            local_end=2,
            quote=chunk.text[0:2],
        )

    altered = replace(chunk, text="X" * len(chunk.text))
    with pytest.raises(ChunkValidationError, match="does not equal"):
        map_chunk_span(
            document,
            altered,
            local_start=0,
            local_end=2,
            quote=altered.text[0:2],
        )

    identity_tampered = replace(chunk)
    object.__setattr__(identity_tampered, "chunk_id", "chunk-" + "0" * 64)
    with pytest.raises(ChunkValidationError, match="identity"):
        map_chunk_span(
            document,
            identity_tampered,
            local_start=0,
            local_end=2,
            quote=chunk.text[0:2],
        )

    outside = DocumentChunk(
        document_id=document.document_id,
        version_id=document.version_id,
        content_hash=document.content_hash,
        start=len(document.text) + 10,
        end=len(document.text) + 13,
        text="abc",
    )
    with pytest.raises(ChunkValidationError, match="bounds"):
        map_chunk_span(
            document,
            outside,
            local_start=0,
            local_end=1,
            quote="a",
        )


def test_diagnostics_do_not_echo_source_passages() -> None:
    secret = "CONFIDENTIAL-SOURCE-PASSAGE"
    document = sample_document(secret)
    chunk = chunk_document(document, 5, 1)[0]
    other_document = sample_document(secret + "!")
    with pytest.raises(ChunkValidationError) as stale_error:
        map_chunk_span(
            other_document,
            chunk,
            local_start=0,
            local_end=2,
            quote=chunk.text[0:2],
        )
    assert secret not in str(stale_error.value)

    with pytest.raises(ChunkValidationError) as local_error:
        map_chunk_span(
            document,
            chunk,
            local_start=0,
            local_end=999,
            quote=secret,
        )
    assert secret not in str(local_error.value)
