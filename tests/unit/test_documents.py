"""Tests for document records, hashing, and normalization diagnostics."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from tekmerion import HASH_ENCODING_CONVENTION, Document, hash_text
from tekmerion.documents.hashing import (
    encode_text_utf8,
    is_sha256_hex,
)
from tekmerion.documents.normalization import (
    NormalizationInfo,
    is_nfc,
    is_nfd,
    normalization_info,
)
from tekmerion.exceptions import DocumentValidationError, ValidationError


def test_known_sha256_of_abc() -> None:
    assert hash_text("abc") == ("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")


def test_known_sha256_of_empty_text() -> None:
    assert hash_text("") == ("e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855")


def test_hash_encoding_convention_is_explicit() -> None:
    lowered = HASH_ENCODING_CONVENTION.lower()
    assert "sha-256" in lowered
    assert "utf-8" in lowered
    assert "no unicode normalization" in lowered


def test_hash_is_sensitive_to_normalization_and_line_endings() -> None:
    nfc = "Café"
    nfd = "Cafe\u0301"
    assert nfc != nfd
    assert hash_text(nfc) != hash_text(nfd)
    assert hash_text("line\nending") != hash_text("line\r\nending")
    assert hash_text("\ufefftext") != hash_text("text")


def test_hash_handles_multilingual_text() -> None:
    values = [
        "Вода замерзает при 0 °C.",
        "Су 0 °C-та қалыпты жағдайда тоңады.",
        "The term «интерференция» (interference) appears here.",
    ]
    hashes = [hash_text(value) for value in values]
    assert len(set(hashes)) == len(values)
    assert all(is_sha256_hex(value) for value in hashes)
    assert all(value == value.lower() for value in hashes)


@pytest.mark.parametrize("value", ["", "abc", "g" * 64, "0" * 63, "0" * 65, None, 1])
def test_is_sha256_hex_rejects_invalid_values(value: object) -> None:
    assert is_sha256_hex(value) is False


def test_is_sha256_hex_accepts_uppercase_hex() -> None:
    assert is_sha256_hex("A" * 64) is True


@pytest.mark.parametrize("value", [5, None, b"bytes", "\ud800"])
def test_hash_text_rejects_nonstrings_and_unencodable_surrogates(value: object) -> None:
    with pytest.raises(DocumentValidationError):
        hash_text(value)


def test_encode_text_utf8_returns_exact_bytes() -> None:
    assert encode_text_utf8("é") == "é".encode()
    with pytest.raises(DocumentValidationError):
        encode_text_utf8(5)


def test_document_defaults_and_metadata() -> None:
    document = Document(
        document_id="doc-1",
        text="Synthetic text.",
        title="Title",
        language="en",
        source_id="source-1",
        source_url="https://example.invalid/doc-1",
        version_id="rev-2",
        created_at="2026-12-15",
        retrieved_at="2026-12-15T12:00:00+08:00",
    )
    assert document.version_id == "rev-2"
    assert document.content_hash == hash_text(document.text)
    assert is_sha256_hex(document.content_hash)
    payload = document.to_dict()
    assert payload["document_id"] == "doc-1"
    assert payload["title"] == "Title"
    assert payload["language"] == "en"
    assert payload["source_url"] == "https://example.invalid/doc-1"
    assert payload["content_hash"] == document.content_hash


def test_document_default_version_is_one() -> None:
    document = Document(document_id="doc-1", text="Text.")
    assert document.version_id == "1"
    assert document.title is None
    assert document.language is None
    assert document.source_url is None


def test_document_allows_empty_text_with_empty_hash() -> None:
    document = Document(document_id="doc-1", text="")
    assert document.content_hash == hash_text("")


def test_document_is_frozen() -> None:
    document = Document(document_id="doc-1", text="Text.")
    with pytest.raises(FrozenInstanceError):
        document.text = "Changed."  # type: ignore[misc]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"document_id": "", "text": "Text."},
        {"document_id": "doc-1", "text": 5},
        {"document_id": "doc-1", "text": "Text.", "title": ""},
        {"document_id": "doc-1", "text": "Text.", "language": " "},
        {"document_id": "doc-1", "text": "Text.", "source_id": 5},
        {"document_id": "doc-1", "text": "Text.", "source_url": ""},
        {"document_id": "doc-1", "text": "Text.", "version_id": ""},
        {"document_id": "doc-1", "text": "Text.", "created_at": ""},
        {"document_id": "doc-1", "text": "Text.", "retrieved_at": ""},
        {"document_id": "doc-1", "text": "bad\ud800"},
    ],
)
def test_document_rejects_invalid_fields(kwargs: dict[str, object]) -> None:
    with pytest.raises((DocumentValidationError, ValidationError)):
        Document(**kwargs)  # type: ignore[arg-type]


def test_document_from_dict_roundtrip() -> None:
    original = Document(
        document_id="doc-1",
        text="Привет, мир!",
        title="Пример",
        language="ru",
        source_id="src-1",
        version_id="v2",
    )
    restored = Document.from_dict(original.to_dict())
    assert restored == original
    assert restored.content_hash == original.content_hash


def test_document_from_dict_without_hash_computes_it() -> None:
    payload = {"document_id": "doc-1", "text": "abc"}
    document = Document.from_dict(payload)
    assert document.content_hash == hash_text("abc")


def test_document_from_dict_accepts_uppercase_hash() -> None:
    text = "Text."
    payload = {
        "document_id": "doc-1",
        "text": text,
        "content_hash": hash_text(text).upper(),
    }
    assert Document.from_dict(payload).content_hash == hash_text(text)


def test_document_from_dict_rejects_content_hash_mismatch() -> None:
    payload = {
        "document_id": "doc-1",
        "text": "Original text.",
        "content_hash": hash_text("Different text."),
    }
    with pytest.raises(DocumentValidationError, match="does not match"):
        Document.from_dict(payload)


@pytest.mark.parametrize("payload", [None, [], "text", 4])
def test_document_from_dict_requires_object(payload: object) -> None:
    with pytest.raises(DocumentValidationError, match="must be an object"):
        Document.from_dict(payload)


def test_document_from_dict_reports_missing_required_fields() -> None:
    with pytest.raises(DocumentValidationError, match="document_id"):
        Document.from_dict({"text": "Text."})
    with pytest.raises(DocumentValidationError, match="text"):
        Document.from_dict({"document_id": "doc-1"})


def test_document_from_dict_rejects_unknown_field() -> None:
    payload = {"document_id": "doc-1", "text": "Text.", "extra": 1}
    with pytest.raises(DocumentValidationError, match="unknown field"):
        Document.from_dict(payload)


def test_document_from_dict_rejects_bad_hash_format() -> None:
    with pytest.raises(DocumentValidationError, match="64-character"):
        Document.from_dict(
            {
                "document_id": "doc-1",
                "text": "Text.",
                "content_hash": "not-a-hash",
            }
        )


def test_document_from_dict_rejects_wrong_field_types_and_empty_optional() -> None:
    with pytest.raises(ValidationError):
        Document.from_dict({"document_id": 5, "text": "Text."})
    with pytest.raises(DocumentValidationError, match="text must be a string"):
        Document.from_dict({"document_id": "doc-1", "text": 5})
    with pytest.raises(ValidationError):
        Document.from_dict({"document_id": "doc-1", "text": "Text.", "title": ""})


def test_normalization_diagnostics_distinguish_nfc_and_nfd() -> None:
    nfc = "Café"
    nfd = "Cafe\u0301"
    assert is_nfc(nfc) is True
    assert is_nfd(nfc) is False
    assert is_nfc(nfd) is False
    assert is_nfd(nfd) is True
    info = normalization_info(nfd)
    assert isinstance(info, NormalizationInfo)
    assert info.is_nfc is False
    assert info.is_nfd is True
    assert info.nfc_equals_original is False
    assert info.nfd_equals_original is True


def test_normalization_diagnostics_do_not_mutate_input() -> None:
    text = "Re\u0301sume\u0301"
    before = text
    normalization_info(text)
    assert text == before
    assert len(text) == 8


@pytest.mark.parametrize("function", [is_nfc, is_nfd, normalization_info])
def test_normalization_diagnostics_reject_nonstring(function: object) -> None:
    with pytest.raises(ValidationError):
        function(5)  # type: ignore[operator]
