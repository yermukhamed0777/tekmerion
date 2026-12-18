"""Tests for supplied-citation batch verification."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

import tekmerion.batch as batch_module
from tekmerion import (
    CitationBatch,
    CitationBatchItem,
    Document,
    DocumentCorpus,
    RetrievalValidationError,
    SerializationError,
    VerificationStatus,
)
from tekmerion.batch import verify_citation_batch
from tekmerion.io import (
    citation_batch_from_payload,
    load_citation_batch_file,
    load_corpus_file,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CORPUS_FIXTURE = PROJECT_ROOT / "examples" / "fixtures" / "corpus.json"
MIXED_FIXTURE = PROJECT_ROOT / "examples" / "fixtures" / "citations_mixed.json"
ALL_VALID_FIXTURE = PROJECT_ROOT / "examples" / "fixtures" / "citations_all_valid.json"


def payload(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def test_all_valid_fixture_is_exact_and_ordered() -> None:
    corpus = load_corpus_file(CORPUS_FIXTURE)
    batch = load_citation_batch_file(ALL_VALID_FIXTURE)
    result = verify_citation_batch(corpus, batch)
    assert result.total == 3
    assert result.all_exact is True
    assert result.counts["EXACT_MATCH"] == 3
    assert sum(result.counts.values()) == 3
    assert [item.index for item in result.items] == [0, 1, 2]
    assert [item.document_ordinal for item in result.items] == [0, 1, 2]
    assert all(
        item.status is VerificationStatus.EXACT_MATCH and item.reason_code == "exact_source_match"
        for item in result.items
    )


def test_mixed_fixture_has_exact_status_and_reason_per_row() -> None:
    corpus = load_corpus_file(CORPUS_FIXTURE)
    batch = load_citation_batch_file(MIXED_FIXTURE)
    result = verify_citation_batch(corpus, batch)
    assert result.total == 6
    assert result.all_exact is False
    expected = [
        (VerificationStatus.EXACT_MATCH, "exact_source_match"),
        (VerificationStatus.DOCUMENT_NOT_FOUND, "document_id_mismatch"),
        (VerificationStatus.VERSION_MISMATCH, "document_version_mismatch"),
        (VerificationStatus.INVALID_SPAN, "reversed_span"),
        (VerificationStatus.QUOTE_MISMATCH, "quoted_text_differs_from_source"),
        (VerificationStatus.MALFORMED_CITATION, "missing_field"),
    ]
    assert [(item.status, item.reason_code) for item in result.items] == expected
    assert [item.index for item in result.items] == list(range(6))
    assert all(item.document_ordinal == 0 for item in result.items)
    assert result.counts == {
        "EXACT_MATCH": 1,
        "DOCUMENT_NOT_FOUND": 1,
        "VERSION_MISMATCH": 1,
        "INVALID_SPAN": 1,
        "QUOTE_MISMATCH": 1,
        "MALFORMED_CITATION": 1,
    }


def test_duplicate_items_are_preserved_as_distinct_rows() -> None:
    batch_payload = payload(ALL_VALID_FIXTURE)
    items = batch_payload["items"]
    assert isinstance(items, list)
    items.append(copy.deepcopy(items[0]))
    batch = citation_batch_from_payload(batch_payload)
    corpus = load_corpus_file(CORPUS_FIXTURE)
    result = verify_citation_batch(corpus, batch)
    assert result.total == 4
    assert [item.index for item in result.items] == [0, 1, 2, 3]
    assert result.items[0].document_ordinal == result.items[3].document_ordinal
    assert result.items[0].status is result.items[3].status
    assert result.counts["EXACT_MATCH"] == 4


def test_stale_snapshot_stops_all_verification_before_any_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    corpus = load_corpus_file(CORPUS_FIXTURE)
    batch_payload = payload(ALL_VALID_FIXTURE)
    batch_payload["snapshot_id"] = "0" * 64
    batch = citation_batch_from_payload(batch_payload)
    calls: list[object] = []

    def forbidden(*args: object, **kwargs: object) -> object:
        calls.append((args, kwargs))
        raise AssertionError("verification must not run for a stale snapshot")

    monkeypatch.setattr(batch_module, "verify_citation", forbidden)
    with pytest.raises(RetrievalValidationError):
        verify_citation_batch(corpus, batch)
    assert calls == []


def test_ordinal_range_is_preflighted_for_all_items_before_verification(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    corpus = load_corpus_file(CORPUS_FIXTURE)
    batch_payload = payload(ALL_VALID_FIXTURE)
    items = batch_payload["items"]
    assert isinstance(items, list)
    items[1]["document_ordinal"] = 99
    batch = citation_batch_from_payload(batch_payload)
    calls: list[object] = []

    def forbidden(*args: object, **kwargs: object) -> object:
        calls.append((args, kwargs))
        raise AssertionError("verification must not run with an invalid ordinal")

    monkeypatch.setattr(batch_module, "verify_citation", forbidden)
    with pytest.raises(RetrievalValidationError):
        verify_citation_batch(corpus, batch)
    assert calls == []


def test_direct_typed_bool_ordinal_is_rejected_before_verification(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    corpus = load_corpus_file(CORPUS_FIXTURE)
    citation = payload(ALL_VALID_FIXTURE)["items"][0]["citation"]  # type: ignore[index]
    batch = CitationBatch(
        snapshot_id=corpus.snapshot_id,
        items=(CitationBatchItem(document_ordinal=True, citation=citation),),  # type: ignore[arg-type]
    )
    calls: list[object] = []

    def forbidden(*args: object, **kwargs: object) -> object:
        calls.append((args, kwargs))
        raise AssertionError("verification must not run with a boolean ordinal")

    monkeypatch.setattr(batch_module, "verify_citation", forbidden)
    with pytest.raises(RetrievalValidationError):
        verify_citation_batch(corpus, batch)
    assert calls == []


def test_bad_citations_are_item_results_not_invalid_envelopes() -> None:
    corpus = load_corpus_file(CORPUS_FIXTURE)
    valid_citation = payload(ALL_VALID_FIXTURE)["items"][0]["citation"].copy()
    unknown_citation = dict(valid_citation)
    unknown_citation["unexpected"] = "SENTINEL_UNKNOWN"
    missing_hash = {key: value for key, value in valid_citation.items() if key != "document_hash"}
    batch = CitationBatch(
        snapshot_id=corpus.snapshot_id,
        items=(
            CitationBatchItem(document_ordinal=0, citation=None),
            CitationBatchItem(document_ordinal=0, citation=unknown_citation),
            CitationBatchItem(document_ordinal=0, citation=missing_hash),
        ),
    )
    result = verify_citation_batch(corpus, batch)
    assert result.total == 3
    assert result.all_exact is False
    assert [(item.status, item.reason_code) for item in result.items] == [
        (VerificationStatus.MALFORMED_CITATION, "citation_not_object"),
        (VerificationStatus.MALFORMED_CITATION, "unknown_field"),
        (VerificationStatus.MALFORMED_CITATION, "missing_field"),
    ]
    assert "SENTINEL_UNKNOWN" not in str(result.to_dict())


def test_out_of_bounds_span_and_unicode_crlf_are_handled_without_normalization() -> None:
    document = Document(
        document_id="A",
        text="café\r\nnext 😀",
        version_id="v1",
    )
    corpus = DocumentCorpus((document,))
    exact = {
        "document_id": "A",
        "document_hash": document.content_hash,
        "document_version": "v1",
        "start": 0,
        "end": 6,
        "quote": "café\r\n",
    }
    changed = dict(exact)
    changed["quote"] = "café\n"
    out_of_bounds = dict(exact)
    out_of_bounds["start"] = 0
    out_of_bounds["end"] = 99
    batch = CitationBatch(
        snapshot_id=corpus.snapshot_id,
        items=(
            CitationBatchItem(0, exact),
            CitationBatchItem(0, changed),
            CitationBatchItem(0, out_of_bounds),
        ),
    )
    result = verify_citation_batch(corpus, batch)
    assert [(item.status, item.reason_code) for item in result.items] == [
        (VerificationStatus.EXACT_MATCH, "exact_source_match"),
        (VerificationStatus.QUOTE_MISMATCH, "quoted_text_differs_from_source"),
        (VerificationStatus.INVALID_SPAN, "out_of_range"),
    ]
    assert result.counts["EXACT_MATCH"] == 1


def test_changed_ordinal_bounds_and_batch_structure_are_rejected() -> None:
    batch_payload = payload(ALL_VALID_FIXTURE)
    assert isinstance(batch_payload["items"], list)
    batch_payload["items"] = []
    with pytest.raises(SerializationError):
        citation_batch_from_payload(batch_payload)

    batch_payload = payload(ALL_VALID_FIXTURE)
    items = batch_payload["items"]
    assert isinstance(items, list)
    batch_payload["items"] = [copy.deepcopy(items[0]) for _ in range(1001)]
    with pytest.raises(SerializationError):
        citation_batch_from_payload(batch_payload)

    batch_payload = payload(ALL_VALID_FIXTURE)
    items = batch_payload["items"]
    assert isinstance(items, list)
    items[0]["document_ordinal"] = True
    with pytest.raises(SerializationError):
        citation_batch_from_payload(batch_payload)

    batch_payload = payload(ALL_VALID_FIXTURE)
    del batch_payload["snapshot_id"]
    with pytest.raises(SerializationError):
        citation_batch_from_payload(batch_payload)

    batch_payload = payload(ALL_VALID_FIXTURE)
    batch_payload["unexpected"] = "SENTINEL_KEY"
    with pytest.raises(SerializationError):
        citation_batch_from_payload(batch_payload)
