"""Tests for strict external citations bound to source identity."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

import tekmerion.external_citations as external_module
from tekmerion import (
    Document,
    ExternalCitation,
    VerificationStatus,
    load_external_citation_file,
    verify_external_citation,
)
from tekmerion.exceptions import RetrievalValidationError, SerializationError
from tekmerion.external_citations import external_citation_from_payload
from tekmerion.io.json_io import load_document_file

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = PROJECT_ROOT / "examples" / "fixtures"
DOCUMENT_FILE = FIXTURES / "offset_document.json"
EXTERNAL_FILE = FIXTURES / "external_utf16.json"
EXPECTED_BOUNDS = {
    "codepoint": {"start": 6, "end": 11},
    "utf8-byte": {"start": 10, "end": 20},
    "utf16-unit": {"start": 7, "end": 12},
}


def fixture_document() -> Document:
    return load_document_file(DOCUMENT_FILE)


def fixture_external() -> ExternalCitation:
    return load_external_citation_file(EXTERNAL_FILE)


def valid_payload() -> dict[str, object]:
    payload = json.loads(EXTERNAL_FILE.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def test_fixture_verifies_all_three_units_with_identical_bounds() -> None:
    doc = fixture_document()
    external = fixture_external()
    for unit, bounds in EXPECTED_BOUNDS.items():
        candidate = replace(
            external,
            unit=unit,
            start=bounds["start"],
            end=bounds["end"],
        )
        result = verify_external_citation(doc, candidate)
        assert result.status is VerificationStatus.EXACT_MATCH
        assert result.reason_code == "exact_source_match"
        assert result.unit == unit
        assert result.document_content_hash == doc.content_hash
        assert result.bounds is not None
        assert result.bounds.to_dict() == EXPECTED_BOUNDS
        assert set(result.to_dict()) == {
            "status",
            "reason_code",
            "unit",
            "document_content_hash",
            "bounds",
        }


@pytest.mark.parametrize(
    ("field", "value", "status", "reason"),
    [
        (
            "document_version",
            "stale-version",
            VerificationStatus.VERSION_MISMATCH,
            "document_version_mismatch",
        ),
        (
            "document_hash",
            "0" * 64,
            VerificationStatus.VERSION_MISMATCH,
            "document_hash_mismatch",
        ),
        (
            "document_id",
            "WRONG-ID",
            VerificationStatus.DOCUMENT_NOT_FOUND,
            "document_id_mismatch",
        ),
        (
            "quote",
            "Қазақы",
            VerificationStatus.QUOTE_MISMATCH,
            "quoted_text_differs_from_source",
        ),
    ],
    ids=["version-only", "hash-only", "id-only", "quote-only"],
)
def test_identity_and_quote_mutations_are_distinct(
    field: str,
    value: str,
    status: VerificationStatus,
    reason: str,
) -> None:
    external = replace(fixture_external(), **{field: value})
    result = verify_external_citation(fixture_document(), external)
    assert result.status is status
    assert result.reason_code == reason
    if field == "quote":
        assert result.bounds is not None
    else:
        assert result.bounds is None
        assert "bounds" not in result.to_dict()


def test_stale_version_with_identical_text_is_version_mismatch() -> None:
    newer = replace(fixture_document(), version_id="2")
    assert newer.text == fixture_document().text
    assert newer.content_hash == fixture_document().content_hash
    result = verify_external_citation(newer, fixture_external())
    assert result.status is VerificationStatus.VERSION_MISMATCH
    assert result.reason_code == "document_version_mismatch"
    assert result.bounds is None


def test_wrong_hash_with_split_offset_fails_identity_before_conversion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    external = replace(
        fixture_external(),
        document_hash="0" * 64,
        unit="utf8-byte",
        start=2,
        end=20,
    )
    called = False

    def forbidden(*args: object, **kwargs: object) -> object:
        nonlocal called
        called = True
        raise AssertionError("conversion must not run after identity failure")

    monkeypatch.setattr(external_module, "convert_offset_span", forbidden)
    result = verify_external_citation(fixture_document(), external)
    assert result.status is VerificationStatus.VERSION_MISMATCH
    assert result.reason_code == "document_hash_mismatch"
    assert result.bounds is None
    assert called is False


def test_matching_identity_with_split_offset_fails_conversion() -> None:
    external = replace(
        fixture_external(),
        unit="utf8-byte",
        start=2,
        end=20,
    )
    with pytest.raises(RetrievalValidationError):
        verify_external_citation(fixture_document(), external)


@pytest.mark.parametrize(
    ("unit", "start", "end"),
    [
        ("codepoint", -1, 11),
        ("codepoint", 11, 6),
        ("codepoint", 6, 6),
        ("utf16-unit", 2, 12),
    ],
    ids=["negative", "reversed", "empty", "split-utf16"],
)
def test_malformed_or_split_offsets_raise_when_identity_matches(
    unit: str,
    start: int,
    end: int,
) -> None:
    external = replace(fixture_external(), unit=unit, start=start, end=end)
    with pytest.raises(RetrievalValidationError):
        verify_external_citation(fixture_document(), external)


def test_canonical_citation_preserves_caller_fields_exactly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    doc = fixture_document()
    base = fixture_external()
    external = replace(
        base,
        document_hash=base.document_hash.upper(),
        quote="Қазақ",
    )
    seen: list[object] = []
    real_verify = external_module.verify_citation

    def spy(document: Document, citation: object):
        seen.append(citation)
        return real_verify(document, citation)

    monkeypatch.setattr(external_module, "verify_citation", spy)
    result = verify_external_citation(doc, external)
    assert result.status is VerificationStatus.EXACT_MATCH
    assert len(seen) == 1
    citation = seen[0]
    assert citation.document_id == external.document_id
    assert citation.document_version == external.document_version
    assert citation.document_hash == external.document_hash
    assert citation.quote == external.quote
    assert (citation.start, citation.end) == (6, 11)


def test_bom_crlf_emoji_and_combining_marks_verify_exactly() -> None:
    quote = "e\u0301\r\nҚазақ"
    doc = Document(
        document_id="bom-example",
        version_id="1",
        text="\ufeffA😀" + quote,
    )
    external = ExternalCitation(
        document_id=doc.document_id,
        document_version=doc.version_id,
        document_hash=doc.content_hash,
        quote=quote,
        unit="codepoint",
        start=3,
        end=12,
    )
    result = verify_external_citation(doc, external)
    assert result.status is VerificationStatus.EXACT_MATCH
    assert result.bounds is not None
    assert result.bounds.codepoint.to_dict() == {"start": 3, "end": 12}


@pytest.mark.parametrize(
    "field",
    [
        "document_id",
        "document_version",
        "document_hash",
        "quote",
        "unit",
        "start",
        "end",
    ],
)
def test_missing_required_citation_fields_are_rejected(field: str) -> None:
    payload = valid_payload()
    citation = payload["citation"]
    assert isinstance(citation, dict)
    del citation[field]
    with pytest.raises(SerializationError):
        external_citation_from_payload(payload)


@pytest.mark.parametrize(
    "field",
    [
        "document_id",
        "document_version",
        "document_hash",
        "quote",
        "unit",
        "start",
        "end",
    ],
)
def test_null_required_citation_fields_are_rejected(field: str) -> None:
    payload = valid_payload()
    citation = payload["citation"]
    assert isinstance(citation, dict)
    citation[field] = None
    with pytest.raises(SerializationError):
        external_citation_from_payload(payload)


@pytest.mark.parametrize(
    "mutation",
    ["unknown-envelope", "unknown-citation", "wrong-kind", "wrong-schema", "citation-list"],
)
def test_unknown_fields_and_wrong_envelopes_are_rejected(mutation: str) -> None:
    payload = valid_payload()
    if mutation == "unknown-envelope":
        payload["PRIVATE_UNKNOWN_ENVELOPE_SENTINEL"] = "x"
    elif mutation == "unknown-citation":
        citation = payload["citation"]
        assert isinstance(citation, dict)
        citation["PRIVATE_UNKNOWN_FIELD_SENTINEL"] = "x"
    elif mutation == "wrong-kind":
        payload["kind"] = "tekmerion.citation"
    elif mutation == "wrong-schema":
        payload["schema_version"] = "2.0"
    else:
        payload["citation"] = []
    with pytest.raises(SerializationError) as error:
        external_citation_from_payload(payload)
    assert "PRIVATE_" not in str(error.value)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("document_id", " "),
        ("document_version", ""),
        ("document_hash", "x"),
        ("quote", ""),
        ("unit", "utf-16"),
        ("start", True),
        ("end", 1.0),
    ],
)
def test_malformed_structure_values_are_rejected(field: str, value: object) -> None:
    payload = valid_payload()
    citation = payload["citation"]
    assert isinstance(citation, dict)
    citation[field] = value
    with pytest.raises(SerializationError):
        external_citation_from_payload(payload)


def test_uppercase_hash_is_valid_and_preserved() -> None:
    payload = valid_payload()
    citation = payload["citation"]
    assert isinstance(citation, dict)
    citation["document_hash"] = str(citation["document_hash"]).upper()
    parsed = external_citation_from_payload(payload)
    assert parsed.document_hash == citation["document_hash"]
    assert parsed.document_hash.isupper()


def test_loader_wraps_missing_duplicate_utf8_and_oversized_files_safely(
    tmp_path: Path,
) -> None:
    missing = tmp_path / "PRIVATE_MISSING_EXTERNAL_SENTINEL.json"
    with pytest.raises(SerializationError) as error:
        load_external_citation_file(missing)
    assert "PRIVATE_MISSING_EXTERNAL_SENTINEL" not in str(error.value)

    duplicate = tmp_path / "PRIVATE_DUPLICATE_EXTERNAL_SENTINEL.json"
    citation = valid_payload()["citation"]
    citation_json = json.dumps(citation, ensure_ascii=False)
    duplicate.write_text(
        '{"schema_version":"1.0","schema_version":"1.0",'
        '"kind":"tekmerion.external_citation","citation":' + citation_json + "}",
        encoding="utf-8",
    )
    with pytest.raises(SerializationError) as error:
        load_external_citation_file(duplicate)
    assert "PRIVATE_DUPLICATE_EXTERNAL_SENTINEL" not in str(error.value)

    invalid_utf8 = tmp_path / "PRIVATE_UTF8_EXTERNAL_SENTINEL.json"
    invalid_utf8.write_bytes(b"\xff")
    with pytest.raises(SerializationError) as error:
        load_external_citation_file(invalid_utf8)
    assert "PRIVATE_UTF8_EXTERNAL_SENTINEL" not in str(error.value)

    oversized = tmp_path / "PRIVATE_OVERSIZED_EXTERNAL_SENTINEL.json"
    oversized.write_text(json.dumps(valid_payload()), encoding="utf-8")
    with pytest.raises(SerializationError) as error:
        load_external_citation_file(oversized, max_bytes=50)
    assert "PRIVATE_OVERSIZED_EXTERNAL_SENTINEL" not in str(error.value)
