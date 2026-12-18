"""Unit tests for explicit local-text corpus import."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tekmerion import Document, DocumentCorpus
from tekmerion.corpus import MAX_DOCUMENTS, MAX_TEXT_BYTES
from tekmerion.corpus_import import (
    CorpusSource,
    build_corpus,
    write_corpus_file,
)
from tekmerion.exceptions import RetrievalValidationError, SerializationError
from tekmerion.io import (
    DEFAULT_MAX_JSON_BYTES,
    corpus_to_bytes,
    load_corpus_file,
)

EXPECTED_SNAPSHOT = "a15bf6dd17e918dfe30493278b9fc3d3c30a62fe3d233ef59c29119b77a31fd3"
PROJECT_ROOT = Path(__file__).resolve().parents[2]


def write_bytes(path: Path, data: bytes) -> Path:
    path.write_bytes(data)
    return path


def three_sources(root: Path) -> list[CorpusSource]:
    root.mkdir(parents=True, exist_ok=True)
    first = write_bytes(root / "first.txt", b"aaaa")
    second = write_bytes(root / "second.txt", b"baa")
    third = write_bytes(root / "third.txt", b"aaaa")
    return [
        CorpusSource("A", "v1", first),
        CorpusSource("A", "v2", second),
        CorpusSource("B", "v1", third),
    ]


def assert_safe_message(exc: BaseException, *sentinels: str) -> None:
    message = str(exc)
    for sentinel in sentinels:
        assert sentinel not in message


def test_three_file_example_matches_expected_snapshot(tmp_path: Path) -> None:
    sources = three_sources(tmp_path / "inputs")
    result = build_corpus(sources)
    corpus = result.corpus
    assert corpus.snapshot_id == EXPECTED_SNAPSHOT
    assert corpus.document_count == 3
    assert corpus.total_text_bytes == 11
    assert [(d.document_id, d.version_id, d.text) for d in corpus.documents] == [
        ("A", "v1", "aaaa"),
        ("A", "v2", "baa"),
        ("B", "v1", "aaaa"),
    ]
    assert [d.content_hash for d in corpus.documents] == [
        hashlib.sha256(b"aaaa").hexdigest(),
        hashlib.sha256(b"baa").hexdigest(),
        hashlib.sha256(b"aaaa").hexdigest(),
    ]
    data = corpus_to_bytes(corpus)
    assert result.serialized_bytes == len(data)
    payload = json.loads(data.decode("utf-8"))
    assert payload["schema_version"] == "1.0"
    assert payload["kind"] == "tekmerion.corpus"
    assert payload["expected_snapshot_id"] == EXPECTED_SNAPSHOT
    assert [item["document_id"] for item in payload["documents"]] == ["A", "A", "B"]
    assert [item["version_id"] for item in payload["documents"]] == ["v1", "v2", "v1"]
    assert [item["content_hash"] for item in payload["documents"]] == [
        document.content_hash for document in corpus.documents
    ]
    for document in payload["documents"]:
        assert document["title"] is None
        assert document["language"] is None
        assert document["source_id"] is None
        assert document["source_url"] is None
        assert document["created_at"] is None
        assert document["retrieved_at"] is None
    output = tmp_path / "out" / "corpus.json"
    output.parent.mkdir()
    written = write_corpus_file(sources, output)
    assert written.snapshot_id == EXPECTED_SNAPSHOT
    assert output.read_bytes() == data
    reloaded = load_corpus_file(output)
    assert reloaded.snapshot_id == EXPECTED_SNAPSHOT
    assert reloaded.documents == corpus.documents
    assert reloaded.total_text_bytes == 11


def test_safe_summary_omits_text_and_identities_while_output_contains_them(
    tmp_path: Path,
) -> None:
    root = tmp_path / "SECRET_DIR_NAME"
    root.mkdir()
    sentinel_text = "SENTINEL_TEXT_PAYLOAD"
    sentinel_id = "SENTINEL_DOC_ID"
    path = write_bytes(root / "SENTINEL_FILE_NAME.txt", sentinel_text.encode("utf-8"))
    result = build_corpus([CorpusSource(sentinel_id, "SENTINEL_VERSION", path)])
    summary = result.corpus.to_dict()
    assert set(summary) == {
        "snapshot_version",
        "snapshot_id",
        "document_count",
        "total_text_bytes",
    }
    summary_text = json.dumps(summary) + json.dumps(result.to_dict()) + repr(result)
    for sentinel in (
        sentinel_text,
        sentinel_id,
        "SENTINEL_VERSION",
        "SECRET_DIR_NAME",
        "SENTINEL_FILE_NAME",
        "inputs",
    ):
        assert sentinel not in summary_text
    data = corpus_to_bytes(result.corpus).decode("utf-8")
    assert sentinel_text in data
    assert sentinel_id in data
    assert "SECRET_DIR_NAME" not in data
    assert "SENTINEL_FILE_NAME" not in data


def test_paths_never_become_metadata(tmp_path: Path) -> None:
    path = write_bytes(tmp_path / "author_jane_2024_English.txt", b"hello")
    result = build_corpus([CorpusSource("D", "v1", path)])
    document = result.corpus.documents[0]
    assert document.title is None
    assert document.language is None
    assert document.source_id is None
    assert document.source_url is None
    assert document.created_at is None
    assert document.retrieved_at is None
    assert document.document_id == "D"
    assert document.version_id == "v1"


def test_identical_bytes_from_different_input_directories(tmp_path: Path) -> None:
    first = build_corpus(three_sources(tmp_path / "one"))
    second = build_corpus(three_sources(tmp_path / "two"))
    assert corpus_to_bytes(first.corpus) == corpus_to_bytes(second.corpus)
    assert first.snapshot_id == second.snapshot_id == EXPECTED_SNAPSHOT


def test_changed_content_changes_snapshot(tmp_path: Path) -> None:
    sources = three_sources(tmp_path / "a")
    original = build_corpus(sources)
    write_bytes(Path(sources[2].path), b"aaab")
    changed = build_corpus(sources)
    assert changed.snapshot_id != original.snapshot_id == EXPECTED_SNAPSHOT
    assert changed.corpus.documents[2].content_hash != original.corpus.documents[2].content_hash


def test_same_file_reused_for_two_identities(tmp_path: Path) -> None:
    shared = write_bytes(tmp_path / "shared.txt", b"aaaa")
    result = build_corpus(
        [
            CorpusSource("A", "v1", shared),
            CorpusSource("B", "v1", shared),
        ]
    )
    first, second = result.corpus.documents
    assert first.text == second.text == "aaaa"
    assert first.content_hash == second.content_hash
    assert (first.document_id, second.document_id) == ("A", "B")
    assert result.corpus.document_count == 2


def test_distinct_versions_are_preserved(tmp_path: Path) -> None:
    first = write_bytes(tmp_path / "a.txt", b"version one")
    second = write_bytes(tmp_path / "b.txt", b"version two")
    result = build_corpus(
        [
            CorpusSource("A", "v1", first),
            CorpusSource("A", "v2", second),
            ("A", "v3", first),
        ]
    )
    assert [(d.document_id, d.version_id) for d in result.corpus.documents] == [
        ("A", "v1"),
        ("A", "v2"),
        ("A", "v3"),
    ]
    assert result.corpus.documents[0].text == result.corpus.documents[2].text


def test_duplicate_identity_version_rejected_before_reading(tmp_path: Path) -> None:
    missing = tmp_path / "missing.txt"
    with pytest.raises(RetrievalValidationError, match="duplicate"):
        build_corpus(
            [
                CorpusSource("A", "v1", missing),
                CorpusSource("A", "v1", tmp_path / "also_missing.txt"),
            ]
        )
    file_path = write_bytes(tmp_path / "present.txt", b"aaaa")
    with pytest.raises(RetrievalValidationError, match="duplicate"):
        build_corpus(
            [
                CorpusSource("A", "v1", file_path),
                CorpusSource("A", "v1", file_path),
            ]
        )


def test_entry_count_bounds_are_preflighted(tmp_path: Path) -> None:
    missing = tmp_path / "missing.txt"
    with pytest.raises(RetrievalValidationError, match="at least one"):
        build_corpus([])
    accepted_file = write_bytes(tmp_path / "empty.txt", b"")
    accepted = build_corpus(
        [CorpusSource(f"D{index}", "v1", accepted_file) for index in range(MAX_DOCUMENTS)]
    )
    assert accepted.corpus.document_count == MAX_DOCUMENTS
    with pytest.raises(RetrievalValidationError, match="at most 128"):
        build_corpus(
            [CorpusSource(f"D{index}", "v1", missing) for index in range(MAX_DOCUMENTS + 1)]
        )


def test_generator_entries_are_consumed_with_bounded_lookahead(tmp_path: Path) -> None:
    missing = tmp_path / "missing.txt"
    consumed = 0

    def entries():
        nonlocal consumed
        while True:
            consumed += 1
            yield CorpusSource(f"D{consumed}", "v1", missing)

    with pytest.raises(RetrievalValidationError, match="at most 128"):
        build_corpus(entries())
    assert consumed == MAX_DOCUMENTS + 1


def test_source_container_and_entry_types_are_validated(tmp_path: Path) -> None:
    path = write_bytes(tmp_path / "a.txt", b"a")
    source = CorpusSource("A", "v1", path)
    for bad in ("text", b"bytes", {"A": source}, {source}, frozenset({source}), 42):
        with pytest.raises(RetrievalValidationError):
            build_corpus(bad)  # type: ignore[arg-type]
    for bad_entry in (["A", "v1", str(path)], ("A", "v1"), "A v1 path", 5):
        with pytest.raises(RetrievalValidationError):
            build_corpus([bad_entry])  # type: ignore[list-item]
    assert build_corpus([("A", "v1", str(path))]).corpus.document_count == 1


@pytest.mark.parametrize("document_id", ["", "   ", 5, None, "bad\ud800"])
def test_invalid_identities_are_rejected(tmp_path: Path, document_id: object) -> None:
    path = write_bytes(tmp_path / "a.txt", b"a")
    with pytest.raises(RetrievalValidationError) as caught:
        build_corpus([CorpusSource(document_id, "v1", path)])  # type: ignore[arg-type]
    assert_safe_message(caught.value, str(path), "bad")


@pytest.mark.parametrize("version_id", ["", "\t\n", None, 7, "bad\udfff"])
def test_invalid_versions_are_rejected(tmp_path: Path, version_id: object) -> None:
    path = write_bytes(tmp_path / "a.txt", b"a")
    with pytest.raises(RetrievalValidationError):
        build_corpus([CorpusSource("A", version_id, path)])  # type: ignore[arg-type]


def test_identity_strings_are_preserved_unchanged(tmp_path: Path) -> None:
    path = write_bytes(tmp_path / "a.txt", b"x")
    result = build_corpus([CorpusSource(" Док-α ", " v1 ", path)])
    document = result.corpus.documents[0]
    assert document.document_id == " Док-α "
    assert document.version_id == " v1 "


@pytest.mark.parametrize(
    "bad_path",
    [
        "",
        "   *.txt",
        "data/*.txt",
        "data/file?.txt",
        "data/[ab].txt",
        "https://example.com/doc.txt",
        "http://example.com/doc.txt",
        "file:///C:/tmp/doc.txt",
        "ftp://example.com/doc.txt",
        "\\\\server\\share\\doc.txt",
        "//server/share/doc.txt",
        "nul\x00bad",
        b"bytes-path.txt",
        None,
        42,
    ],
)
def test_non_local_path_forms_are_rejected(tmp_path: Path, bad_path: object) -> None:
    with pytest.raises(RetrievalValidationError) as caught:
        build_corpus([CorpusSource("A", "v1", bad_path)])  # type: ignore[arg-type]
    assert_safe_message(caught.value, "example.com", "server", "doc.txt", "bad")


def test_glob_form_does_not_prevent_opening_matching_files(tmp_path: Path) -> None:
    real = write_bytes(tmp_path / "real.txt", b"aaaa")
    sentinel = "SENTINEL_TEXT_NEVER_READ"
    with pytest.raises(RetrievalValidationError, match="glob"):
        build_corpus(
            [
                CorpusSource("A", "v1", real),
                CorpusSource("B", "v1", tmp_path / "*.txt"),
            ]
        )
    write_bytes(tmp_path / "other.txt", sentinel.encode("utf-8"))
    with pytest.raises(RetrievalValidationError):
        build_corpus([CorpusSource("C", "v1", tmp_path / "*.txt")])


def test_missing_directory_and_special_files_are_rejected(tmp_path: Path) -> None:
    missing = tmp_path / "TOPSECRET_MISSING.txt"
    with pytest.raises(RetrievalValidationError) as caught:
        build_corpus([CorpusSource("A", "v1", missing)])
    assert_safe_message(caught.value, "TOPSECRET_MISSING", str(tmp_path))

    directory = tmp_path / "TOPSECRET_DIR"
    directory.mkdir()
    with pytest.raises(RetrievalValidationError) as caught:
        build_corpus([CorpusSource("A", "v1", directory)])
    assert_safe_message(caught.value, "TOPSECRET_DIR", str(tmp_path))

    with pytest.raises(RetrievalValidationError) as caught:
        build_corpus([CorpusSource("A", "v1", os.devnull)])
    assert_safe_message(caught.value, os.devnull)


def test_regular_file_open_uses_nonblocking_flag_when_available(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    path = write_bytes(tmp_path / "a.txt", b"a")
    real_open = os.open
    flags: list[int] = []

    def spy(open_path: str, open_flags: int, *args: object, **kwargs: object) -> int:
        flags.append(open_flags)
        return real_open(open_path, open_flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", spy)
    result = build_corpus([CorpusSource("A", "v1", path)])
    assert result.corpus.document_count == 1
    assert flags
    if hasattr(os, "O_NONBLOCK"):
        assert flags[0] & os.O_NONBLOCK


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="FIFO special files require os.mkfifo")
def test_fifo_input_is_rejected_without_blocking(tmp_path: Path) -> None:
    fifo = tmp_path / "special.fifo"
    os.mkfifo(fifo)
    script = "\n".join(
        [
            "import sys",
            "from pathlib import Path",
            "from tekmerion.corpus_import import CorpusSource, build_corpus",
            "from tekmerion.exceptions import RetrievalValidationError",
            "try:",
            "    build_corpus([CorpusSource('A', 'v1', Path(sys.argv[1]))])",
            "except RetrievalValidationError:",
            "    raise SystemExit(0)",
            "raise SystemExit(1)",
        ]
    )
    result = subprocess.run(
        [sys.executable, "-c", script, str(fifo)],
        cwd=PROJECT_ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr


def test_invalid_utf8_is_rejected_without_echoing_bytes(tmp_path: Path) -> None:
    for index, data in enumerate(
        (
            b"\xff\xfeSENTINEL",
            b"ok\x80SENTINEL",
            b"\xed\xa0\x80SENTINEL",
            b"\xe2\x82",
        )
    ):
        path = write_bytes(tmp_path / f"bad{index}.txt", data)
        with pytest.raises(RetrievalValidationError) as caught:
            build_corpus([CorpusSource("A", "v1", path)])
        assert_safe_message(caught.value, "SENTINEL", str(path), "bad")
        assert caught.value.__cause__ is None


def test_exact_text_preservation_for_newlines_whitespace_and_unicode(
    tmp_path: Path,
) -> None:
    raw_texts = [
        "line1\r\nline2\nline3\rline4\ttab",
        "  leading and trailing  \n",
        "",
        "e\u0301 combining marks stay decomposed; é composed stays composed",
        "Привет әлем 中文 😀 \r\n",
    ]
    sources: list[CorpusSource] = []
    for index, text in enumerate(raw_texts):
        path = write_bytes(tmp_path / f"doc{index}.txt", text.encode("utf-8"))
        sources.append(CorpusSource("D", f"v{index}", path))
    result = build_corpus(sources)
    for document, expected in zip(result.corpus.documents, raw_texts, strict=True):
        assert document.text == expected
        assert document.content_hash == hashlib.sha256(expected.encode("utf-8")).hexdigest()
    assert result.corpus.documents[0].text.count("\r\n") == 1
    assert result.corpus.documents[0].text.count("\n") == 2
    assert len(result.corpus.documents[3].text) == len(raw_texts[3])


def test_multilingual_code_point_offsets_are_preserved(tmp_path: Path) -> None:
    text = "\ufeffПривет әлем 😀 aa"
    path = write_bytes(tmp_path / "multi.txt", text.encode("utf-8"))
    result = build_corpus([CorpusSource("M", "v1", path)])
    document = result.corpus.documents[0]
    assert document.text == text
    start = document.text.index("aa")
    assert start == len("\ufeffПривет әлем 😀 ")
    assert document.text[start : start + 2] == "aa"
    tail = document.text.index("😀")
    assert document.text[tail : tail + 1] == "😀"


def test_leading_bom_is_preserved_as_text_at_offset_zero(tmp_path: Path) -> None:
    payload = b"\xef\xbb\xbfaaaa"
    path = write_bytes(tmp_path / "bom.txt", payload)
    plain_path = write_bytes(tmp_path / "plain.txt", b"aaaa")
    bom_result = build_corpus([CorpusSource("A", "v1", path)])
    plain_result = build_corpus([CorpusSource("A", "v1", plain_path)])
    bom_document = bom_result.corpus.documents[0]
    assert bom_document.text == "\ufeffaaaa"
    assert len(bom_document.text) == 5
    assert bom_document.content_hash == hashlib.sha256(payload).hexdigest()
    assert bom_document.content_hash != plain_result.corpus.documents[0].content_hash
    assert bom_document.text.index("aa") == 1
    assert bom_document.text[1:3] == "aa"
    assert bom_result.snapshot_id != plain_result.snapshot_id
    bom_output = tmp_path / "bom_corpus.json"
    write_corpus_file([CorpusSource("A", "v1", path)], bom_output)
    reloaded = load_corpus_file(bom_output)
    assert reloaded.documents[0].text == "\ufeffaaaa"


def test_text_limit_exact_and_over_with_override(tmp_path: Path) -> None:
    first = write_bytes(tmp_path / "a.txt", b"12345")
    exact = build_corpus([CorpusSource("A", "v1", first)], max_text_bytes=5)
    assert exact.corpus.total_text_bytes == 5
    with pytest.raises(RetrievalValidationError, match="UTF-8 bytes"):
        build_corpus([CorpusSource("A", "v1", first)], max_text_bytes=4)
    over = write_bytes(tmp_path / "b.txt", b"123456")
    with pytest.raises(RetrievalValidationError, match="UTF-8 bytes"):
        build_corpus([CorpusSource("A", "v1", over)], max_text_bytes=5)


def test_aggregate_text_limit_spans_multiple_files(tmp_path: Path) -> None:
    first = write_bytes(tmp_path / "a.txt", b"abc")
    second = write_bytes(tmp_path / "b.txt", b"def")
    exact = build_corpus(
        [CorpusSource("A", "v1", first), CorpusSource("B", "v1", second)],
        max_text_bytes=6,
    )
    assert exact.corpus.total_text_bytes == 6
    with pytest.raises(RetrievalValidationError, match="UTF-8 bytes"):
        build_corpus(
            [CorpusSource("A", "v1", first), CorpusSource("B", "v1", second)],
            max_text_bytes=5,
        )


def test_serialized_json_limit_is_independent_and_counts_escaping(
    tmp_path: Path,
) -> None:
    plain = write_bytes(tmp_path / "plain.txt", b"A" * 40)
    quoted = write_bytes(tmp_path / "quoted.txt", b'"' * 40)
    probe = build_corpus([CorpusSource("A", "v1", plain)])
    exact_length = probe.serialized_bytes
    exact = build_corpus(
        [CorpusSource("A", "v1", plain)],
        max_text_bytes=40,
        max_json_bytes=exact_length,
    )
    assert exact.serialized_bytes == exact_length
    with pytest.raises(SerializationError, match="limit"):
        build_corpus(
            [CorpusSource("A", "v1", plain)],
            max_text_bytes=40,
            max_json_bytes=exact_length - 1,
        )
    assert probe.serialized_bytes >= 40
    with pytest.raises(SerializationError, match="limit"):
        build_corpus(
            [CorpusSource("A", "v1", quoted)],
            max_text_bytes=40,
            max_json_bytes=exact_length,
        )


def test_limit_overrides_are_validated(tmp_path: Path) -> None:
    path = write_bytes(tmp_path / "a.txt", b"a")
    source = [CorpusSource("A", "v1", path)]
    for bad in (0, -1, True, 1.5, "10"):
        with pytest.raises(RetrievalValidationError):
            build_corpus(source, max_text_bytes=bad)  # type: ignore[arg-type]
        with pytest.raises(RetrievalValidationError):
            build_corpus(source, max_json_bytes=bad)  # type: ignore[arg-type]
    with pytest.raises(RetrievalValidationError):
        build_corpus(source, max_text_bytes=MAX_TEXT_BYTES + 1)
    with pytest.raises(RetrievalValidationError):
        build_corpus(source, max_json_bytes=DEFAULT_MAX_JSON_BYTES + 1)


def test_default_serialized_size_limit_exact_and_over(tmp_path: Path) -> None:
    probe = DocumentCorpus((Document(document_id="A", version_id="v1", text=""),))
    overhead = len(corpus_to_bytes(probe))
    exact_text_length = DEFAULT_MAX_JSON_BYTES - overhead
    assert exact_text_length < MAX_TEXT_BYTES
    exact_file = tmp_path / "exact.txt"
    exact_file.write_bytes(b"a" * exact_text_length)
    result = build_corpus([CorpusSource("A", "v1", exact_file)])
    assert result.serialized_bytes == DEFAULT_MAX_JSON_BYTES
    over_file = tmp_path / "over.txt"
    over_file.write_bytes(b"a" * (exact_text_length + 1))
    with pytest.raises(SerializationError, match=str(DEFAULT_MAX_JSON_BYTES)):
        build_corpus([CorpusSource("A", "v1", over_file)])


def test_default_source_text_limit_exact_and_over(tmp_path: Path) -> None:
    exact_file = tmp_path / "text_exact.txt"
    exact_file.write_bytes(b"a" * MAX_TEXT_BYTES)
    with pytest.raises(SerializationError, match="serialized corpus"):
        build_corpus([CorpusSource("A", "v1", exact_file)])
    over_file = tmp_path / "text_over.txt"
    over_file.write_bytes(b"a" * (MAX_TEXT_BYTES + 1))
    with pytest.raises(RetrievalValidationError, match=str(MAX_TEXT_BYTES)):
        build_corpus([CorpusSource("A", "v1", over_file)])


def test_escaped_json_expansion_with_default_limits(tmp_path: Path) -> None:
    text_length = math.ceil(DEFAULT_MAX_JSON_BYTES / 6) + 4096
    assert text_length < MAX_TEXT_BYTES
    path = tmp_path / "expanding.txt"
    path.write_bytes(b"\x01" * text_length)
    with pytest.raises(SerializationError, match="serialized corpus"):
        build_corpus([CorpusSource("A", "v1", path)])


def test_write_creates_exact_bytes_and_reloads(tmp_path: Path) -> None:
    sources = three_sources(tmp_path / "src")
    expected = corpus_to_bytes(build_corpus(sources).corpus)
    output = tmp_path / "new" / "corpus.json"
    output.parent.mkdir()
    summary = write_corpus_file(sources, output)
    assert summary.snapshot_id == EXPECTED_SNAPSHOT
    assert output.read_bytes() == expected
    reloaded = load_corpus_file(output)
    assert reloaded.snapshot_id == EXPECTED_SNAPSHOT
    assert reloaded.documents == build_corpus(sources).corpus.documents


def test_existing_output_is_refused_and_preserved(tmp_path: Path) -> None:
    sources = three_sources(tmp_path / "src")
    output = write_bytes(tmp_path / "existing.json", b"SENTINEL_EXISTING_OUTPUT")
    with pytest.raises(RetrievalValidationError, match="already exists") as caught:
        write_corpus_file(sources, output)
    assert_safe_message(caught.value, "existing.json", str(tmp_path), "SENTINEL")
    assert output.read_bytes() == b"SENTINEL_EXISTING_OUTPUT"


def test_special_output_path_is_rejected(tmp_path: Path) -> None:
    sources = three_sources(tmp_path / "src")
    with pytest.raises(RetrievalValidationError):
        write_corpus_file(sources, os.devnull)


def test_output_colliding_with_input_is_refused_without_modification(
    tmp_path: Path,
) -> None:
    sources = three_sources(tmp_path / "src")
    first = Path(sources[0].path)
    original = first.read_bytes()
    with pytest.raises(RetrievalValidationError, match="already exists"):
        write_corpus_file(sources, first)
    assert first.read_bytes() == original
    assert first.read_bytes() == b"aaaa"
    assert not (tmp_path / "src" / "corpus.json").exists()


def test_final_bad_input_leaves_no_output(tmp_path: Path) -> None:
    first = write_bytes(tmp_path / "good.txt", b"aaaa")
    bad = write_bytes(tmp_path / "bad.txt", b"\xff\xfe")
    output = tmp_path / "new_corpus.json"
    with pytest.raises(RetrievalValidationError):
        write_corpus_file(
            [
                CorpusSource("A", "v1", first),
                CorpusSource("B", "v1", bad),
            ],
            output,
        )
    assert not output.exists()
    assert list(tmp_path.glob("new_corpus*")) == []


def test_invalid_output_paths_are_rejected(tmp_path: Path) -> None:
    path = write_bytes(tmp_path / "a.txt", b"a")
    sources = [CorpusSource("A", "v1", path)]
    directory = tmp_path / "dir_out"
    directory.mkdir()
    for bad in (
        "",
        "https://example.com/out.json",
        "out*.json",
        "//server/share/out.json",
        directory,
        tmp_path / "missing_parent" / "out.json",
    ):
        with pytest.raises(RetrievalValidationError) as caught:
            write_corpus_file(sources, bad)
        assert_safe_message(caught.value, "example.com", "server", "out*.json")
    assert list(tmp_path.glob("*.json")) == []


def test_relocation_of_built_corpus_is_parseable_by_existing_loader(
    tmp_path: Path,
) -> None:
    sources = three_sources(tmp_path / "src")
    output = tmp_path / "corpus.json"
    result = write_corpus_file(sources, output)
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["expected_snapshot_id"] == result.snapshot_id
    assert re.fullmatch(r"[0-9a-f]{64}", result.snapshot_id)
    assert "tmp" not in output.read_text(encoding="utf-8").lower()
    assert str(tmp_path) not in output.read_text(encoding="utf-8")
