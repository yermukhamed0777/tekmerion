"""Tests for versioned JSON parsing, envelopes, and dataset loading."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

from tekmerion import (
    Citation,
    Document,
    VerificationStatus,
)
from tekmerion.exceptions import SerializationError
from tekmerion.io.json_io import (
    CITATION_KIND,
    DEFAULT_MAX_JSON_BYTES,
    DOCUMENT_KIND,
    SCHEMA_VERSION,
    citation_to_envelope,
    citation_to_payload,
    document_from_payload,
    document_to_envelope,
    document_to_payload,
    evaluation_case_from_payload,
    evaluation_dataset_from_payload,
    load_citation_payload_file,
    load_document_file,
    load_evaluation_dataset_file,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BENCHMARK = PROJECT_ROOT / "datasets" / "synthetic" / "citation_benchmark.json"
WATER_DOCUMENT = PROJECT_ROOT / "examples" / "fixtures" / "water_document.json"
WATER_CITATION = PROJECT_ROOT / "examples" / "fixtures" / "water_citation.json"


def write_text(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def write_json(path: Path, payload: object) -> Path:
    return write_text(path, json.dumps(payload, ensure_ascii=False, indent=2))


def document() -> Document:
    return Document(
        document_id="doc-1",
        text="Water freezes at 0°C.",
        title="Synthetic",
        language="en",
        version_id="2",
    )


def test_document_envelope_and_payload() -> None:
    value = document()
    payload = document_to_payload(value)
    envelope = document_to_envelope(value)
    assert payload["document_id"] == "doc-1"
    assert envelope["schema_version"] == SCHEMA_VERSION
    assert envelope["kind"] == DOCUMENT_KIND
    assert envelope["document"] == payload
    with pytest.raises(SerializationError):
        document_to_payload("not-a-document")  # type: ignore[arg-type]


def test_citation_envelope_and_payload() -> None:
    citation = Citation(
        citation_id="c-1",
        document_id="doc-1",
        document_hash="A" * 64,
        document_version="2",
        start=0,
        end=5,
        quote="Water",
    )
    payload = citation_to_payload(citation)
    envelope = citation_to_envelope(citation)
    assert payload["document_hash"] == "A" * 64
    assert envelope["kind"] == CITATION_KIND
    assert envelope["citation"] == payload
    with pytest.raises(SerializationError):
        citation_to_payload("not-a-citation")  # type: ignore[arg-type]
    with pytest.raises(SerializationError):
        citation_to_envelope("not-a-citation")  # type: ignore[arg-type]


def test_load_document_and_citation_example_files() -> None:
    value = load_document_file(WATER_DOCUMENT)
    assert value.document_id == "example-water"
    payload = load_citation_payload_file(WATER_CITATION)
    assert isinstance(payload, dict)
    assert payload["quote"] == "Water freezes at 0°"
    assert payload["document_hash"] == value.content_hash


def test_load_document_file_roundtrip_and_bom(work_tmp: Path) -> None:
    value = document()
    path = write_json(work_tmp / "document.json", document_to_envelope(value))
    assert load_document_file(path) == value
    bom_path = work_tmp / "bom.json"
    bom_path.write_text(json.dumps(document_to_envelope(value)), encoding="utf-8-sig")
    assert load_document_file(bom_path) == value


def test_load_citation_payload_returns_malformed_payload_for_verifier(work_tmp: Path) -> None:
    envelope = {
        "schema_version": "1.0",
        "kind": CITATION_KIND,
        "citation": {"document_id": "doc-1"},
    }
    path = write_json(work_tmp / "citation.json", envelope)
    assert load_citation_payload_file(path) == {"document_id": "doc-1"}

    scalar_path = write_json(
        work_tmp / "scalar_citation.json",
        {"schema_version": "1.0", "kind": CITATION_KIND, "citation": "not-an-object"},
    )
    assert load_citation_payload_file(scalar_path) == "not-an-object"


def test_load_dataset_before_dataset_validation(work_tmp: Path) -> None:
    envelope = {
        "schema_version": "1.0",
        "kind": "tekmerion.evaluation_dataset",
        "name": "Raw citation",
        "cases": [
            {
                "case_id": "c1",
                "category": "malformed",
                "expected_accept": False,
                "expected_status": "MALFORMED_CITATION",
                "document": None,
                "citation": "not-an-object",
            }
        ],
    }
    path = write_json(work_tmp / "dataset.json", envelope)
    dataset = load_evaluation_dataset_file(path)
    assert dataset.cases[0].citation == "not-an-object"


def test_dataset_example_loads() -> None:
    dataset = load_evaluation_dataset_file(BENCHMARK)
    assert dataset.name == "Synthetic multilingual citation benchmark"
    assert len(dataset.cases) == 24
    assert dataset.cases[0].expected_status is VerificationStatus.EXACT_MATCH


@pytest.mark.parametrize(
    "missing",
    ["schema_version", "kind", "document"],
)
def test_document_envelope_requires_fields(work_tmp: Path, missing: str) -> None:
    envelope = document_to_envelope(document())
    del envelope[missing]
    path = write_json(work_tmp / "document.json", envelope)
    with pytest.raises(SerializationError, match=missing):
        load_document_file(path)


def test_document_envelope_rejects_unknown_field_version_and_kind(work_tmp: Path) -> None:
    envelope = document_to_envelope(document())
    envelope["extra"] = 1
    path = write_json(work_tmp / "document.json", envelope)
    with pytest.raises(SerializationError, match="unknown field"):
        load_document_file(path)

    envelope = document_to_envelope(document())
    envelope["schema_version"] = "2.0"
    path = write_json(work_tmp / "document.json", envelope)
    with pytest.raises(SerializationError, match="unsupported schema version"):
        load_document_file(path)

    envelope = document_to_envelope(document())
    envelope["kind"] = "tekmerion.citation"
    path = write_json(work_tmp / "document.json", envelope)
    with pytest.raises(SerializationError, match="expected 'tekmerion.document'"):
        load_document_file(path)


def test_document_envelope_rejects_non_object_document(work_tmp: Path) -> None:
    path = write_json(
        work_tmp / "document.json",
        {"schema_version": "1.0", "kind": DOCUMENT_KIND, "document": []},
    )
    with pytest.raises(SerializationError, match=r"\$\.document"):
        load_document_file(path)


def test_document_file_rejects_hash_mismatch(work_tmp: Path) -> None:
    envelope = document_to_envelope(document())
    doc = envelope["document"]
    assert isinstance(doc, dict)
    doc["content_hash"] = "0" * 64
    path = write_json(work_tmp / "document.json", envelope)
    with pytest.raises(SerializationError, match="does not match"):
        load_document_file(path)


def test_document_from_payload_wraps_record_errors() -> None:
    with pytest.raises(SerializationError, match=r"\$\.document"):
        document_from_payload({"document_id": "doc-1"}, path="$.document")


def test_citation_envelope_validation(work_tmp: Path) -> None:
    envelope = citation_to_envelope(
        Citation(
            document_id="d",
            document_hash="a" * 64,
            start=0,
            end=1,
            quote="x",
        )
    )
    missing = copy.deepcopy(envelope)
    del missing["kind"]
    path = write_json(work_tmp / "citation.json", missing)
    with pytest.raises(SerializationError, match="kind"):
        load_citation_payload_file(path)
    unknown = copy.deepcopy(envelope)
    unknown["extra"] = True
    path = write_json(work_tmp / "citation.json", unknown)
    with pytest.raises(SerializationError, match="unknown field"):
        load_citation_payload_file(path)


def test_json_errors_duplicate_keys_and_nonfinite_tokens(work_tmp: Path) -> None:
    path = write_text(work_tmp / "bad.json", "{not valid json")
    with pytest.raises(SerializationError, match="Invalid JSON"):
        load_document_file(path)

    path = write_text(
        work_tmp / "duplicate.json",
        '{"schema_version": "1.0", "schema_version": "1.0"}',
    )
    with pytest.raises(SerializationError, match="Duplicate JSON object key"):
        load_document_file(path)

    path = write_text(work_tmp / "nan.json", '{"schema_version": NaN}')
    with pytest.raises(SerializationError, match="Non-standard JSON constant"):
        load_document_file(path)

    path = write_text(work_tmp / "infinity.json", '{"x": Infinity}')
    with pytest.raises(SerializationError, match="Non-standard JSON constant"):
        load_citation_payload_file(path)


def test_file_encoding_and_missing_file_errors(work_tmp: Path) -> None:
    path = work_tmp / "invalid-utf8.json"
    path.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(SerializationError, match="UTF-8"):
        load_document_file(path)
    with pytest.raises(FileNotFoundError):
        load_evaluation_dataset_file(work_tmp / "missing.json")


def test_file_size_limit_and_validation(work_tmp: Path) -> None:
    path = write_json(work_tmp / "document.json", document_to_envelope(document()))
    with pytest.raises(SerializationError, match="exceeds the configured limit"):
        load_document_file(path, max_bytes=10)
    with pytest.raises(SerializationError, match="positive integer"):
        load_document_file(path, max_bytes=0)
    with pytest.raises(SerializationError, match="positive integer"):
        load_document_file(path, max_bytes=True)  # type: ignore[arg-type]
    with pytest.raises(SerializationError, match="positive integer"):
        load_evaluation_dataset_file(path, max_bytes="10")  # type: ignore[arg-type]
    assert DEFAULT_MAX_JSON_BYTES >= 1024 * 1024


def test_evaluation_dataset_payload_validation(work_tmp: Path) -> None:
    base = json.loads(BENCHMARK.read_text(encoding="utf-8"))
    assert evaluation_dataset_from_payload(base).name == base["name"]

    cases = [
        ("cases not list", lambda p: p.update({"cases": {}})),
        ("empty cases", lambda p: p.update({"cases": []})),
        ("wrong kind", lambda p: p.update({"kind": "other"})),
        ("wrong version", lambda p: p.update({"schema_version": "2.0"})),
        ("missing name", lambda p: p.pop("name")),
        ("unknown top", lambda p: p.update({"extra": 1})),
        ("empty description", lambda p: p.update({"description": ""})),
        ("duplicate ids", lambda p: p["cases"][1].update({"case_id": p["cases"][0]["case_id"]})),
        (
            "missing case field",
            lambda p: p["cases"][0].pop("citation"),
        ),
        (
            "unknown case field",
            lambda p: p["cases"][0].update({"extra": 1}),
        ),
        (
            "invalid document",
            lambda p: p["cases"][0].update({"document": {"document_id": "d"}}),
        ),
        (
            "inconsistent accept",
            lambda p: p["cases"][0].update(
                {"expected_accept": False, "expected_status": "EXACT_MATCH"}
            ),
        ),
        (
            "invalid expected status",
            lambda p: p["cases"][0].update({"expected_status": "BOGUS"}),
        ),
        (
            "invalid expected accept type",
            lambda p: p["cases"][0].update({"expected_accept": "yes"}),
        ),
    ]
    for index, (label, mutate) in enumerate(cases):
        payload = copy.deepcopy(base)
        mutate(payload)
        with pytest.raises(SerializationError, match="."):
            path = write_json(work_tmp / f"dataset-{index}.json", payload)
            load_evaluation_dataset_file(path)
        assert label


def test_evaluation_dataset_requires_object_root(work_tmp: Path) -> None:
    path = write_json(work_tmp / "dataset.json", [])
    with pytest.raises(SerializationError, match="expected a JSON object"):
        load_evaluation_dataset_file(path)


def test_evaluation_case_payload_rejects_missing_required_fields() -> None:
    with pytest.raises(SerializationError, match="case_id"):
        evaluation_case_from_payload({}, path="$.cases[0]")


def test_nonfinite_float_number_is_rejected_by_parser(work_tmp: Path) -> None:
    text = '{"schema_version": "1.0", "kind": "tekmerion.citation", "citation": {"start": 1e999}}'
    path = write_text(work_tmp / "overflow-float.json", text)
    with pytest.raises(SerializationError, match="Non-finite JSON number"):
        load_citation_payload_file(path)


def test_huge_integer_literal_is_rejected_at_default_digit_limit(work_tmp: Path) -> None:
    if not hasattr(sys, "set_int_max_str_digits"):
        pytest.skip("Python 3.10 has no decimal integer digit limit")
    previous_limit = sys.get_int_max_str_digits()
    try:
        sys.set_int_max_str_digits(640)
        huge = "9" * 1000
        text = (
            '{"schema_version": "1.0", "kind": "tekmerion.citation", '
            '"citation": {"document_id": "d", "document_hash": "' + "a" * 64 + '", '
            '"start": ' + huge + ', "end": 1, "quote": "x"}}'
        )
        path = write_text(work_tmp / "digit-limit.json", text)
        with pytest.raises(SerializationError, match="Invalid JSON"):
            load_citation_payload_file(path)
    finally:
        sys.set_int_max_str_digits(previous_limit)


def test_nonfinite_float_error_message_is_bounded(work_tmp: Path) -> None:
    token = "1e" + "9" * 99_998
    text = (
        '{"schema_version": "1.0", "kind": "tekmerion.citation", '
        f'"citation": {{"start": {token}}}}}'
    )
    path = write_text(work_tmp / "huge-float.json", text)
    with pytest.raises(SerializationError) as excinfo:
        load_citation_payload_file(path)
    message = str(excinfo.value)
    assert len(message) <= 256
    assert "100000 characters total" in message
