"""Tests for ordered version-aware document corpora."""

from __future__ import annotations

import itertools
import json
import subprocess
import sys
from pathlib import Path

import pytest

from tekmerion import Document, DocumentCorpus
from tekmerion.corpus import (
    CORPUS_SNAPSHOT_VERSION,
    MAX_DOCUMENTS,
    MAX_TEXT_BYTES,
)
from tekmerion.exceptions import RetrievalValidationError

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MULTILINGUAL_SNAPSHOT_ID = "81eacf94e091044438fa777d67c6809eb5d50177c4e8c1f6b341b26e2481dbc1"
EMPTY_SNAPSHOT_ID = "4d2f3d297f00ad26416747c50fd8b403f5ebb6c12be9aef17ae4055b9bb4a47f"


def multilingual_documents() -> tuple[Document, Document]:
    return (
        Document(
            document_id="doc-привет-қазақ-😀",
            version_id="v1-β",
            text="Привет, Қазақ! 😀 café",
        ),
        Document(
            document_id="doc-日本語",
            version_id="版-2",
            text="日本語 test",
        ),
    )


def test_multilingual_snapshot_is_pinned_and_fresh_process_stable() -> None:
    corpus = DocumentCorpus(multilingual_documents())
    assert corpus.snapshot_id == MULTILINGUAL_SNAPSHOT_ID
    assert corpus.total_text_bytes == 50

    code = (
        "from tekmerion import Document, DocumentCorpus\n"
        "docs = (\n"
        "    Document(document_id='doc-привет-қазақ-😀', version_id='v1-β', "
        "text='Привет, Қазақ! 😀 café'),\n"
        "    Document(document_id='doc-日本語', version_id='版-2', "
        "text='日本語 test'),\n"
        ")\n"
        "print(DocumentCorpus(docs).snapshot_id)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=PROJECT_ROOT,
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == MULTILINGUAL_SNAPSHOT_ID


def test_order_version_text_and_metadata_effects() -> None:
    first = Document(document_id="A", version_id="1", text="aaaa")
    second = Document(document_id="B", version_id="1", text="baa")
    assert (
        DocumentCorpus((first, second)).snapshot_id != DocumentCorpus((second, first)).snapshot_id
    )

    version_changed = Document(document_id="A", version_id="2", text="aaaa")
    text_changed = Document(document_id="A", version_id="1", text="aaab")
    base_id = DocumentCorpus((first,)).snapshot_id
    assert DocumentCorpus((version_changed,)).snapshot_id != base_id
    assert DocumentCorpus((text_changed,)).snapshot_id != base_id

    metadata_one = Document(
        document_id="A",
        version_id="1",
        text="aaaa",
        title="Title one",
        source_id="source-one",
        source_url="https://example.invalid/one",
        created_at="2026-01-01",
    )
    metadata_two = Document(
        document_id="A",
        version_id="1",
        text="aaaa",
        title="Title two",
        source_id="source-two",
        source_url="https://example.invalid/two",
        retrieved_at="2026-12-15",
    )
    assert (
        DocumentCorpus((metadata_one,)).snapshot_id == DocumentCorpus((metadata_two,)).snapshot_id
    )


def test_duplicate_pairs_and_conflicting_content_are_rejected() -> None:
    document = Document(document_id="A", version_id="1", text="aaaa")
    with pytest.raises(RetrievalValidationError, match="duplicate"):
        DocumentCorpus((document, document))
    conflicting = Document(document_id="A", version_id="1", text="aaab")
    with pytest.raises(RetrievalValidationError, match="conflicting"):
        DocumentCorpus((document, conflicting))


def test_different_versions_and_distinct_ids_with_equal_text_are_valid() -> None:
    a_v1 = Document(document_id="A", version_id="v1", text="aaaa")
    a_v2 = Document(document_id="A", version_id="v2", text="aaaa")
    b_v1 = Document(document_id="B", version_id="v1", text="aaaa")
    corpus = DocumentCorpus((a_v1, a_v2, b_v1))
    assert corpus.document_count == 3
    assert a_v1.content_hash == a_v2.content_hash == b_v1.content_hash


def test_empty_corpus_and_empty_document_are_valid() -> None:
    empty_corpus = DocumentCorpus(())
    assert empty_corpus.snapshot_id == EMPTY_SNAPSHOT_ID
    assert empty_corpus.document_count == 0
    assert empty_corpus.total_text_bytes == 0
    assert empty_corpus.to_dict() == {
        "snapshot_version": CORPUS_SNAPSHOT_VERSION,
        "snapshot_id": EMPTY_SNAPSHOT_ID,
        "document_count": 0,
        "total_text_bytes": 0,
    }

    empty_document = Document(document_id="empty", text="")
    corpus = DocumentCorpus((empty_document,))
    assert corpus.document_count == 1
    assert corpus.total_text_bytes == 0


def test_one_shot_inputs_and_caller_list_mutation_do_not_change_corpus() -> None:
    first = Document(document_id="A", text="aaaa")
    second = Document(document_id="B", text="baa")
    source = [first, second]
    corpus = DocumentCorpus(iter(source))
    original_id = corpus.snapshot_id
    source.append(Document(document_id="C", text="other"))
    source[0] = Document(document_id="A", version_id="2", text="changed")
    assert corpus.documents == (first, second)
    assert corpus.snapshot_id == original_id

    generator = (document for document in (first, second))
    DocumentCorpus(generator)
    assert list(generator) == []


def test_exact_and_over_document_and_text_byte_limits() -> None:
    allowed = tuple(
        Document(document_id=f"doc-{index}", text="a") for index in range(MAX_DOCUMENTS)
    )
    corpus = DocumentCorpus(allowed)
    assert corpus.document_count == MAX_DOCUMENTS
    with pytest.raises(RetrievalValidationError, match="at most 128"):
        DocumentCorpus((*allowed, Document(document_id="extra", text="a")))

    exact_text = "a" * MAX_TEXT_BYTES
    exact = DocumentCorpus((Document(document_id="exact", text=exact_text),))
    assert exact.total_text_bytes == MAX_TEXT_BYTES
    with pytest.raises(RetrievalValidationError, match="exceeds"):
        DocumentCorpus((Document(document_id="over", text=exact_text + "a"),))


def test_document_limit_is_validated_incrementally() -> None:
    yielded: list[int] = []

    def documents() -> object:
        for index in itertools.count():
            yielded.append(index)
            yield Document(document_id=f"doc-{index}", text="")

    with pytest.raises(RetrievalValidationError, match="at most 128"):
        DocumentCorpus(documents())  # type: ignore[arg-type]
    assert len(yielded) == MAX_DOCUMENTS + 1


@pytest.mark.parametrize(
    "source",
    [
        set(),
        frozenset(),
        {},
        "documents",
        b"documents",
        123,
        [object()],
    ],
    ids=[
        "set",
        "frozenset",
        "mapping",
        "string",
        "bytes",
        "integer",
        "wrong-item-type",
    ],
)
def test_unordered_or_wrong_types_are_rejected(source: object) -> None:
    with pytest.raises(RetrievalValidationError):
        DocumentCorpus(source)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "field",
    ["document_id", "version_id"],
)
def test_invalid_identity_encoding_is_safe(field: str) -> None:
    sentinel = "IDENTITY_ENCODING_SENTINEL"
    kwargs = {
        "document_id": f"doc-{sentinel}",
        "version_id": "v1",
        "text": "safe text",
    }
    kwargs[field] = f"{sentinel}-\ud800"
    document = Document(**kwargs)
    with pytest.raises(RetrievalValidationError) as excinfo:
        DocumentCorpus((document,))
    assert sentinel not in str(excinfo.value)


def test_raw_text_and_identity_stay_out_of_errors_and_safe_records() -> None:
    sentinel = "CORPUS_PRIVATE_SENTINEL"
    document = Document(
        document_id=f"doc-{sentinel}",
        version_id=f"v-{sentinel}",
        title=f"title-{sentinel}",
        text=f"source-{sentinel}",
    )
    corpus = DocumentCorpus((document,))
    serialized = json.dumps(corpus.to_dict(), ensure_ascii=True)
    assert set(corpus.to_dict()) == {
        "snapshot_version",
        "snapshot_id",
        "document_count",
        "total_text_bytes",
    }
    assert sentinel not in serialized
    assert sentinel not in repr(corpus)

    duplicate = Document(
        document_id=f"doc-{sentinel}",
        version_id=f"v-{sentinel}",
        text=f"source-{sentinel}",
    )
    with pytest.raises(RetrievalValidationError) as excinfo:
        DocumentCorpus((document, duplicate))
    assert sentinel not in str(excinfo.value)


def test_total_text_bytes_counts_utf8_not_code_points() -> None:
    corpus = DocumentCorpus((Document(document_id="emoji", text="😀"),))
    assert len("😀") == 1
    assert corpus.total_text_bytes == 4
