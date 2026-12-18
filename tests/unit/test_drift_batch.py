"""Tests for batch citation drift against one target revision."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

import tekmerion.drift as drift_module
from tekmerion import (
    CitationBatchItem,
    Document,
    DocumentCorpus,
    RetrievalValidationError,
    check_citation_drift,
    check_citation_drift_batch,
)
from tekmerion.batch import CitationBatch, verify_citation_batch
from tekmerion.io.json_io import load_citation_batch_file, load_corpus_file

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = PROJECT_ROOT / "examples" / "fixtures"
CORPUS_FIXTURE = FIXTURES / "corpus.json"
MIXED_FIXTURE = FIXTURES / "citations_mixed.json"
ALL_VALID_FIXTURE = FIXTURES / "citations_all_valid.json"
PAIRED_FIXTURE = FIXTURES / "drift_batch_paired.json"
UNCHANGED_FIXTURE = FIXTURES / "drift_batch_unchanged.json"
SNAPSHOT = "a15bf6dd17e918dfe30493278b9fc3d3c30a62fe3d233ef59c29119b77a31fd3"


def fixture_corpus() -> DocumentCorpus:
    return load_corpus_file(CORPUS_FIXTURE)


def load_batch(name: Path) -> CitationBatch:
    return load_citation_batch_file(name)


def citation_for(document: Document, *, start: int, end: int) -> dict[str, object]:
    return {
        "document_id": document.document_id,
        "document_hash": document.content_hash,
        "document_version": document.version_id,
        "start": start,
        "end": end,
        "quote": document.text[start:end],
    }


def test_mixed_fixture_counts_and_verify_batch_agreement() -> None:
    corpus = fixture_corpus()
    batch = load_batch(MIXED_FIXTURE)
    result = check_citation_drift_batch(corpus, batch, target_ordinal=1)
    verified = verify_citation_batch(corpus, batch)
    assert result.total == 6
    assert result.source_ordinal == 0
    assert result.target_ordinal == 1
    assert result.counts == {
        "unchanged": 0,
        "moved": 1,
        "ambiguous": 0,
        "absent": 0,
        "source_failed": 5,
    }
    assert result.all_unchanged is False
    first = result.items[0]
    assert first.source_verified is True
    assert first.drift == "moved"
    assert first.ambiguous_lower_bound is False
    assert [(match.start, match.end) for match in first.target_matches] == [(1, 3)]
    for index in range(1, 6):
        item = result.items[index]
        assert item.source_verified is False
        assert item.source_status is verified.items[index].status
        assert item.source_reason_code == verified.items[index].reason_code
        assert item.drift is None
        assert item.ambiguous_lower_bound is False
        assert item.target_matches == ()


def test_paired_fixture_matches_single_citation_api() -> None:
    corpus = fixture_corpus()
    batch = load_batch(PAIRED_FIXTURE)
    result = check_citation_drift_batch(corpus, batch, target_ordinal=1)
    assert result.counts == {
        "unchanged": 1,
        "moved": 1,
        "ambiguous": 1,
        "absent": 1,
        "source_failed": 0,
    }
    assert [item.drift for item in result.items] == [
        "unchanged",
        "moved",
        "ambiguous",
        "absent",
    ]
    for item, batch_item in zip(result.items, batch.items, strict=True):
        single = check_citation_drift(
            corpus,
            batch_item.citation,
            source_ordinal=0,
            target_ordinal=1,
            expected_snapshot_id=SNAPSHOT,
        )
        assert item.source_verified == single.source_verified
        assert item.source_status is single.source_status
        assert item.source_reason_code == single.source_reason_code
        assert item.drift == single.drift
        assert item.ambiguous_lower_bound == single.ambiguous_lower_bound
        assert item.target_matches == single.target_matches
    ambiguous = result.items[2]
    assert ambiguous.ambiguous_lower_bound is True
    assert [(match.start, match.end) for match in ambiguous.target_matches] == [
        (1, 2),
        (2, 3),
    ]


def test_all_unchanged_success_and_duplicate_items() -> None:
    result = check_citation_drift_batch(
        fixture_corpus(),
        load_batch(UNCHANGED_FIXTURE),
        target_ordinal=1,
    )
    assert result.total == 2
    assert result.counts == {
        "unchanged": 2,
        "moved": 0,
        "ambiguous": 0,
        "absent": 0,
        "source_failed": 0,
    }
    assert result.all_unchanged is True
    assert [item.drift for item in result.items] == ["unchanged", "unchanged"]
    assert result.items[0].to_dict()["index"] == 0
    assert result.items[1].to_dict()["index"] == 1


def test_mixed_sources_are_invalid_but_verify_batch_still_accepts_them() -> None:
    corpus = fixture_corpus()
    batch = load_batch(ALL_VALID_FIXTURE)
    assert verify_citation_batch(corpus, batch).all_exact is True
    with pytest.raises(RetrievalValidationError):
        check_citation_drift_batch(corpus, batch, target_ordinal=1)


def test_invalid_preflight_makes_zero_drift_checks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    corpus = fixture_corpus()
    paired = load_batch(PAIRED_FIXTURE)
    all_valid = load_batch(ALL_VALID_FIXTURE)
    bad_final = replace(
        paired,
        items=paired.items[:-1] + (replace(paired.items[-1], document_ordinal=99),),
    )
    bool_source = replace(
        paired,
        items=(replace(paired.items[0], document_ordinal=True),),
    )
    cases: list[tuple[CitationBatch, object]] = [
        (all_valid, 1),
        (replace(paired, snapshot_id="0" * 64), 1),
        (CitationBatch(snapshot_id=SNAPSHOT, items=()), 1),
        (
            CitationBatch(
                snapshot_id=SNAPSHOT,
                items=tuple(paired.items[0] for _ in range(1001)),
            ),
            1,
        ),
        (paired, 2),
        (paired, 0),
        (paired, True),
        (bad_final, 1),
        (bool_source, 1),
    ]
    calls = 0

    def forbidden(*args: object, **kwargs: object) -> object:
        nonlocal calls
        calls += 1
        raise AssertionError("preflight must fail before any item drift check")

    monkeypatch.setattr(drift_module, "check_citation_drift", forbidden)
    for batch, target in cases:
        with pytest.raises(RetrievalValidationError):
            check_citation_drift_batch(corpus, batch, target_ordinal=target)
    assert calls == 0


def test_same_version_label_is_rejected_before_processing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = Document(document_id="A", version_id="v1", text="aa")
    target = Document(document_id="A", version_id="v2", text="aa")
    corpus = DocumentCorpus((source, target))
    object.__setattr__(target, "version_id", "v1")
    batch = CitationBatch(
        snapshot_id=corpus.snapshot_id,
        items=(CitationBatchItem(0, citation_for(source, start=0, end=2)),),
    )
    called = False

    def forbidden(*args: object, **kwargs: object) -> object:
        nonlocal called
        called = True
        raise AssertionError("no item may run after failed preflight")

    monkeypatch.setattr(drift_module, "check_citation_drift", forbidden)
    with pytest.raises(RetrievalValidationError):
        check_citation_drift_batch(corpus, batch, target_ordinal=1)
    assert called is False


def test_source_failures_do_not_search_target_and_later_items_continue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    corpus = fixture_corpus()
    paired = load_batch(PAIRED_FIXTURE)
    first_item = paired.items[0]
    bad_citation = dict(first_item.citation)  # type: ignore[arg-type]
    bad_citation["quote"] = "zz"
    batch = CitationBatch(
        snapshot_id=SNAPSHOT,
        items=(
            replace(first_item, citation=bad_citation),
            paired.items[1],
        ),
    )
    real_iter = drift_module.iter_literal_citations
    calls: list[str] = []

    def spy(document: Document, quote: str):
        calls.append(document.version_id)
        return real_iter(document, quote)

    monkeypatch.setattr(drift_module, "iter_literal_citations", spy)
    result = check_citation_drift_batch(corpus, batch, target_ordinal=1)
    assert calls == ["v2"]
    assert result.items[0].source_verified is False
    assert result.items[0].drift is None
    assert result.items[0].target_matches == ()
    assert result.items[1].source_verified is True
    assert result.items[1].drift == "moved"
    assert result.counts["source_failed"] == 1
    assert result.counts["moved"] == 1


def test_source_failures_do_not_search_target_in_mixed_fixture(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_iter = drift_module.iter_literal_citations
    calls = 0

    def spy(document: Document, quote: str):
        nonlocal calls
        calls += 1
        return real_iter(document, quote)

    monkeypatch.setattr(drift_module, "iter_literal_citations", spy)
    result = check_citation_drift_batch(
        fixture_corpus(),
        load_batch(MIXED_FIXTURE),
        target_ordinal=1,
    )
    assert calls == 1
    assert result.items[0].drift == "moved"
    assert all(item.drift is None for item in result.items[1:])


def test_overlapping_target_occurrences_are_ambiguous() -> None:
    all_valid = load_batch(ALL_VALID_FIXTURE)
    second = all_valid.items[1]
    assert second.document_ordinal == 1
    batch = CitationBatch(
        snapshot_id=SNAPSHOT,
        items=(CitationBatchItem(1, second.citation),),
    )
    result = check_citation_drift_batch(
        fixture_corpus(),
        batch,
        target_ordinal=0,
    )
    item = result.items[0]
    assert item.drift == "ambiguous"
    assert item.ambiguous_lower_bound is True
    assert [(match.start, match.end) for match in item.target_matches] == [
        (0, 2),
        (1, 3),
    ]


def test_batch_drift_preserves_crlf_emoji_and_combining_marks() -> None:
    quote = "e\u0301e\u0301\r\n😀"
    source = Document(document_id="A", version_id="v1", text=quote)
    target = Document(
        document_id="A",
        version_id="v2",
        text="prefix " + quote + " suffix",
    )
    corpus = DocumentCorpus((source, target))
    batch = CitationBatch(
        snapshot_id=corpus.snapshot_id,
        items=(CitationBatchItem(0, citation_for(source, start=0, end=len(quote))),),
    )
    result = check_citation_drift_batch(corpus, batch, target_ordinal=1)
    item = result.items[0]
    assert item.drift == "moved"
    assert [(match.start, match.end) for match in item.target_matches] == [(7, 7 + len(quote))]
    assert str(result.to_dict()).find(quote) == -1
