"""Unit tests for versioned corpus reports and replay verification."""

from __future__ import annotations

import copy
import json
from dataclasses import replace
from pathlib import Path

import pytest

from tekmerion import (
    CorpusLocateReport,
    Document,
    DocumentCorpus,
    VerificationStatus,
)
from tekmerion.corpus import MAX_DOCUMENTS, MAX_TEXT_BYTES
from tekmerion.exceptions import SerializationError
from tekmerion.io import (
    corpus_report_from_payload,
    load_corpus_file,
    load_corpus_report_file,
)
from tekmerion.io.json_io import load_query_string_file
from tekmerion.locate import CorpusLocateHit, locate_corpus
from tekmerion.report import replay_corpus_report

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CORPUS_FIXTURE = PROJECT_ROOT / "examples" / "fixtures" / "corpus.json"
QUERY_FIXTURE = PROJECT_ROOT / "examples" / "fixtures" / "corpus_query.json"


def fixture_report(limit: int = 4) -> CorpusLocateReport:
    corpus = load_corpus_file(CORPUS_FIXTURE)
    query = load_query_string_file(QUERY_FIXTURE)
    return CorpusLocateReport.from_result(
        locate_corpus(corpus, query, limit=limit),
        requested_limit=limit,
    )


def report_payload(limit: int = 4) -> dict[str, object]:
    return fixture_report(limit).to_dict()


def test_canonical_round_trip_is_deterministic() -> None:
    report = fixture_report()
    encoded = report.to_bytes()
    assert encoded == report.to_bytes()
    assert encoded.endswith(b"\n")
    payload = json.loads(encoded)
    reloaded = corpus_report_from_payload(payload)
    assert reloaded == report
    assert reloaded.to_bytes() == encoded
    assert reloaded.schema_version == "1.0"
    assert reloaded.kind == "tekmerion.corpus_report"
    assert reloaded.algorithm == "tekmerion.locate_corpus"
    assert reloaded.algorithm_version == "1.0"
    assert reloaded.requested_limit == 4
    assert reloaded.returned_count == 4
    assert reloaded.truncated is True
    assert reloaded.hits[-1] == CorpusLocateHit(
        document_ordinal=1,
        document_content_hash="665edae6d52666d13e3573cc42f6799ca415b87312c3bd0fa37ea44e0de1fe64",
        start=1,
        end=3,
        status=VerificationStatus.EXACT_MATCH,
        reason_code="exact_source_match",
    )


def test_empty_reports_from_two_queries_are_identical() -> None:
    corpus = load_corpus_file(CORPUS_FIXTURE)
    first = CorpusLocateReport.from_result(
        locate_corpus(corpus, "zz-query-one", limit=4),
        requested_limit=4,
    )
    second = CorpusLocateReport.from_result(
        locate_corpus(corpus, "zz-query-two", limit=4),
        requested_limit=4,
    )
    assert first.to_bytes() == second.to_bytes()
    assert first.returned_count == 0
    assert first.truncated is False
    assert corpus_report_from_payload(json.loads(first.to_bytes())) == first


def test_multilingual_code_point_offsets_round_trip() -> None:
    corpus = DocumentCorpus(
        (
            Document(document_id="A", text="é😀é", version_id="v1"),
            Document(document_id="B", text="日本語😀", version_id="v1"),
        )
    )
    report = CorpusLocateReport.from_result(
        locate_corpus(corpus, "😀", limit=4),
        requested_limit=4,
    )
    assert [(hit.document_ordinal, hit.start, hit.end) for hit in report.hits] == [
        (0, 1, 2),
        (1, 3, 4),
    ]
    reloaded = corpus_report_from_payload(json.loads(report.to_bytes()))
    assert reloaded == report
    assert reloaded.to_bytes() == report.to_bytes()


def test_report_loader_uses_exact_bounded_reader(work_tmp: Path) -> None:
    report = fixture_report()
    path = work_tmp / "report.json"
    path.write_bytes(report.to_bytes())
    assert load_corpus_report_file(path, max_bytes=path.stat().st_size) == report
    with pytest.raises(SerializationError, match="exceeds"):
        load_corpus_report_file(path, max_bytes=path.stat().st_size - 1)


def test_duplicate_json_keys_are_rejected(work_tmp: Path) -> None:
    text = fixture_report().to_json()
    needle = '  "requested_limit": 4,\n'
    assert needle in text
    path = work_tmp / "duplicate-report.json"
    path.write_text(text.replace(needle, needle + needle, 1), encoding="utf-8")
    with pytest.raises(SerializationError, match="Duplicate"):
        load_corpus_report_file(path)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema_version", "2.0"),
        ("kind", "tekmerion.other"),
        ("algorithm", "tekmerion.other"),
        ("algorithm_version", "2.0"),
        ("offset_convention", "byte offsets"),
    ],
)
def test_unsupported_envelope_and_algorithm_values(
    field: str,
    value: object,
) -> None:
    payload = report_payload()
    payload[field] = value
    with pytest.raises(SerializationError):
        corpus_report_from_payload(payload)


def test_unknown_and_missing_fields_are_rejected() -> None:
    payload = report_payload()
    payload["unexpected"] = True
    with pytest.raises(SerializationError):
        corpus_report_from_payload(payload)

    payload = report_payload()
    del payload["requested_limit"]
    with pytest.raises(SerializationError):
        corpus_report_from_payload(payload)

    payload = report_payload()
    hits = payload["hits"]
    assert isinstance(hits, list)
    hits[0]["unexpected"] = True
    with pytest.raises(SerializationError):
        corpus_report_from_payload(payload)

    payload = report_payload()
    del payload["hits"][0]["reason_code"]
    with pytest.raises(SerializationError):
        corpus_report_from_payload(payload)


@pytest.mark.parametrize(
    ("target", "value"),
    [
        ("snapshot", "not-a-hash"),
        ("snapshot", "a" * 63),
        ("hit", "g" * 64),
        ("hit", "a" * 63),
    ],
)
def test_malformed_hashes_are_rejected(target: str, value: str) -> None:
    payload = report_payload()
    if target == "snapshot":
        payload["snapshot_id"] = value
    else:
        payload["hits"][0]["document_content_hash"] = value
    with pytest.raises(SerializationError):
        corpus_report_from_payload(payload)


@pytest.mark.parametrize(
    ("target", "value"),
    [
        ("requested_limit", True),
        ("returned_count", True),
        ("ordinal", True),
        ("start", True),
        ("end", False),
    ],
)
def test_boolean_integers_are_rejected(target: str, value: bool) -> None:
    payload = report_payload()
    if target == "requested_limit":
        payload["requested_limit"] = value
    elif target == "returned_count":
        payload["returned_count"] = value
    elif target == "ordinal":
        payload["hits"][0]["document_ordinal"] = value
    elif target == "start":
        payload["hits"][0]["start"] = value
    else:
        payload["hits"][0]["end"] = value
    with pytest.raises(SerializationError):
        corpus_report_from_payload(payload)


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        ("EXACT_MATCH", "document_hash_mismatch"),
        ("DOCUMENT_NOT_FOUND", "exact_source_match"),
        ("DOCUMENT_NOT_FOUND", "document_hash_mismatch"),
        ("VERSION_MISMATCH", "document_not_available"),
        ("INVALID_SPAN", "offsets_not_integers"),
        ("QUOTE_MISMATCH", "exact_source_match"),
        ("MALFORMED_CITATION", "document_not_available"),
        ("NOT_A_STATUS", "exact_source_match"),
    ],
)
def test_wrong_status_reason_combinations_are_rejected(
    status: str,
    reason: str,
) -> None:
    payload = report_payload()
    payload["hits"][0]["status"] = status
    payload["hits"][0]["reason_code"] = reason
    with pytest.raises(SerializationError):
        corpus_report_from_payload(payload)


@pytest.mark.parametrize(
    ("ordinal", "start", "end"),
    [
        (-1, 0, 2),
        (MAX_DOCUMENTS, 0, 2),
        (0, -1, 2),
        (0, 0, 0),
        (0, 3, 2),
        (0, 0, MAX_TEXT_BYTES + 1),
    ],
)
def test_invalid_ordinal_and_span_bounds_are_rejected(
    ordinal: int,
    start: int,
    end: int,
) -> None:
    payload = report_payload()
    hit = payload["hits"][0]
    hit["document_ordinal"] = ordinal
    hit["start"] = start
    hit["end"] = end
    with pytest.raises(SerializationError):
        corpus_report_from_payload(payload)


def test_duplicate_and_out_of_order_hits_are_rejected() -> None:
    payload = report_payload()
    payload["hits"][1] = copy.deepcopy(payload["hits"][0])
    with pytest.raises(SerializationError):
        corpus_report_from_payload(payload)

    payload = report_payload()
    payload["hits"][0], payload["hits"][1] = payload["hits"][1], payload["hits"][0]
    with pytest.raises(SerializationError):
        corpus_report_from_payload(payload)


@pytest.mark.parametrize(
    "mutation",
    [
        "count",
        "limit",
        "truncated-empty",
        "truncated-short",
    ],
)
def test_inconsistent_count_limit_and_truncation_are_rejected(
    mutation: str,
) -> None:
    payload = report_payload()
    if mutation == "count":
        payload["returned_count"] = 3
    elif mutation == "limit":
        payload["requested_limit"] = 3
    elif mutation == "truncated-empty":
        payload["hits"] = []
        payload["returned_count"] = 0
        payload["truncated"] = True
    else:
        payload["requested_limit"] = 5
        payload["truncated"] = True
    with pytest.raises(SerializationError):
        corpus_report_from_payload(payload)


def test_excessive_requested_limit_is_rejected() -> None:
    payload = report_payload()
    payload["requested_limit"] = 1001
    with pytest.raises(SerializationError):
        corpus_report_from_payload(payload)


def test_replay_accepts_fixture_report() -> None:
    corpus = load_corpus_file(CORPUS_FIXTURE)
    query = load_query_string_file(QUERY_FIXTURE)
    replay = replay_corpus_report(fixture_report(), corpus, query)
    assert replay.matched is True
    assert replay.snapshot_matched is True
    assert replay.hits_verified is True
    assert replay.differences == ()


def test_replay_does_not_trust_recorded_status() -> None:
    corpus = load_corpus_file(CORPUS_FIXTURE)
    query = load_query_string_file(QUERY_FIXTURE)
    report = fixture_report()
    altered_hit = replace(
        report.hits[0],
        status=VerificationStatus.QUOTE_MISMATCH,
        reason_code="quoted_text_differs_from_source",
    )
    altered_report = replace(report, hits=(altered_hit, *report.hits[1:]))
    replay = replay_corpus_report(altered_report, corpus, query)
    assert replay.matched is False
    assert replay.hits_verified is False
    assert "hits[0].status" in replay.differences
    assert "hits[0].reason_code" in replay.differences


def test_replay_does_not_trust_altered_span() -> None:
    corpus = load_corpus_file(CORPUS_FIXTURE)
    query = load_query_string_file(QUERY_FIXTURE)
    report = fixture_report()
    altered_hit = replace(report.hits[-1], start=0, end=1)
    altered_report = replace(report, hits=(*report.hits[:-1], altered_hit))
    replay = replay_corpus_report(altered_report, corpus, query)
    assert replay.matched is False
    assert replay.hits_verified is False
    assert any("span" in difference for difference in replay.differences)
