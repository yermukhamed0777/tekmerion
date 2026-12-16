"""Regression tests for shared-size overrides and snapshot presence."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

import tekmerion.cli as cli_module
from tekmerion import Document
from tekmerion.exceptions import SerializationError
from tekmerion.io import load_corpus_file, load_document_file
from tekmerion.io.json_io import CORPUS_KIND, SCHEMA_VERSION

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CORPUS_FIXTURE = PROJECT_ROOT / "examples" / "fixtures" / "corpus.json"
WATER_DOCUMENT = PROJECT_ROOT / "examples" / "fixtures" / "water_document.json"
QUERY_FIXTURE = PROJECT_ROOT / "examples" / "fixtures" / "corpus_query.json"
EXPECTED_SNAPSHOT = "a15bf6dd17e918dfe30493278b9fc3d3c30a62fe3d233ef59c29119b77a31fd3"


def base_payload() -> dict[str, object]:
    return json.loads(CORPUS_FIXTURE.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "max_bytes",
    [False, True, 0, -1, -2, 1.5, "10", sys.maxsize, 10**40],
    ids=[
        "false",
        "true",
        "zero",
        "minus-one",
        "minus-two",
        "float",
        "string",
        "sys-maxsize",
        "huge-int",
    ],
)
def test_invalid_max_bytes_are_rejected_before_open(
    monkeypatch: pytest.MonkeyPatch,
    max_bytes: object,
) -> None:
    opened: list[Path] = []

    def forbidden_open(path: Path, *args: object, **kwargs: object) -> object:
        opened.append(path)
        raise AssertionError("Path.open must not be called for invalid max_bytes")

    monkeypatch.setattr(Path, "open", forbidden_open)
    with pytest.raises(SerializationError):
        load_corpus_file(
            CORPUS_FIXTURE,
            max_bytes=max_bytes,  # type: ignore[arg-type]
        )
    assert opened == []


@pytest.mark.parametrize("max_bytes", [sys.maxsize, 10**40])
def test_shared_document_loader_rejects_platform_overflow_before_open(
    monkeypatch: pytest.MonkeyPatch,
    max_bytes: int,
) -> None:
    opened: list[Path] = []

    def forbidden_open(path: Path, *args: object, **kwargs: object) -> object:
        opened.append(path)
        raise AssertionError("Path.open must not be called for invalid max_bytes")

    monkeypatch.setattr(Path, "open", forbidden_open)
    with pytest.raises(SerializationError):
        load_document_file(WATER_DOCUMENT, max_bytes=max_bytes)
    assert opened == []


def test_exact_multibyte_file_length_is_accepted_and_one_below_is_rejected(
    work_tmp: Path,
) -> None:
    payload = {
        "schema_version": SCHEMA_VERSION,
        "kind": CORPUS_KIND,
        "documents": [Document(document_id="multibyte", text="café 😀").to_dict()],
    }
    path = work_tmp / "multibyte-corpus.json"
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    data = path.read_bytes()
    assert load_corpus_file(path, max_bytes=len(data)).document_count == 1
    with pytest.raises(SerializationError, match="exceeds"):
        load_corpus_file(path, max_bytes=len(data) - 1)


def test_large_valid_override_uses_bounded_reads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class RecordingStream(io.BytesIO):
        def __init__(self, data: bytes) -> None:
            super().__init__(data)
            self.read_sizes: list[int] = []

        def read(self, size: int = -1) -> bytes:
            self.read_sizes.append(size)
            return super().read(size)

    stream = RecordingStream(CORPUS_FIXTURE.read_bytes())
    monkeypatch.setattr(Path, "open", lambda path, *args, **kwargs: stream)
    corpus = load_corpus_file(
        CORPUS_FIXTURE,
        max_bytes=sys.maxsize - 1,
    )
    assert corpus.snapshot_id == EXPECTED_SNAPSHOT
    assert stream.read_sizes
    assert max(stream.read_sizes) < 1024 * 1024


def test_expected_snapshot_presence_and_value_types() -> None:
    payload = base_payload()
    del payload["expected_snapshot_id"]
    assert load_corpus_snapshot(payload) == EXPECTED_SNAPSHOT

    payload = base_payload()
    payload["expected_snapshot_id"] = EXPECTED_SNAPSHOT.lower()
    assert load_corpus_snapshot(payload) == EXPECTED_SNAPSHOT
    payload["expected_snapshot_id"] = EXPECTED_SNAPSHOT.upper()
    assert load_corpus_snapshot(payload) == EXPECTED_SNAPSHOT

    for bad_snapshot in (None, "0" * 64):
        payload = base_payload()
        payload["expected_snapshot_id"] = bad_snapshot
        with pytest.raises(SerializationError):
            load_corpus_snapshot(payload)

    for bad_type in (1, True, {}, []):
        payload = base_payload()
        payload["expected_snapshot_id"] = bad_type
        with pytest.raises(SerializationError):
            load_corpus_snapshot(payload)

    for malformed in ("", "a" * 63, "g" * 64, "not-a-hash"):
        payload = base_payload()
        payload["expected_snapshot_id"] = malformed
        with pytest.raises(SerializationError):
            load_corpus_snapshot(payload)

    payload = base_payload()
    payload["documents"] = list(reversed(payload["documents"]))  # type: ignore[arg-type]
    payload["expected_snapshot_id"] = None
    with pytest.raises(SerializationError):
        load_corpus_snapshot(payload)


def load_corpus_snapshot(payload: dict[str, object]) -> str:
    from tekmerion.io import corpus_from_payload

    return corpus_from_payload(payload).snapshot_id


def test_bad_expected_snapshot_never_invokes_search(
    work_tmp: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    calls: list[object] = []

    def spy(*args: object, **kwargs: object) -> object:
        calls.append((args, kwargs))
        raise AssertionError("search should not run for invalid corpus")

    monkeypatch.setattr(cli_module, "locate_corpus", spy)
    for reversed_documents in (False, True):
        payload = base_payload()
        if reversed_documents:
            payload["documents"] = list(reversed(payload["documents"]))  # type: ignore[arg-type]
        payload["expected_snapshot_id"] = None
        corpus_path = work_tmp / f"bad-null-{reversed_documents}.json"
        corpus_path.write_text(json.dumps(payload), encoding="utf-8")
        assert (
            cli_module.main(
                [
                    "locate-corpus",
                    str(corpus_path),
                    "--query-file",
                    str(QUERY_FIXTURE),
                    "--limit",
                    "4",
                ]
            )
            == 2
        )
        captured = capsys.readouterr()
        assert captured.out == ""
        assert json.loads(captured.err)["kind"] == "tekmerion.cli_error"
    assert calls == []
