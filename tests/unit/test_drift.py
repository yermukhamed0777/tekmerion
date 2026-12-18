"""Tests for citation offset drift between corpus versions."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import tekmerion.drift as drift_module
from tekmerion import (
    Citation,
    Document,
    DocumentCorpus,
    RetrievalValidationError,
    VerificationStatus,
    check_citation_drift,
)
from tekmerion.io import load_corpus_file
from tekmerion.io.json_io import load_citation_payload_file

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CORPUS_FIXTURE = PROJECT_ROOT / "examples" / "fixtures" / "corpus.json"
DRIFT_FIXTURE = PROJECT_ROOT / "examples" / "fixtures" / "drift_a_v1.json"
ALL_VALID_FIXTURE = PROJECT_ROOT / "examples" / "fixtures" / "citations_all_valid.json"
SNAPSHOT = "a15bf6dd17e918dfe30493278b9fc3d3c30a62fe3d233ef59c29119b77a31fd3"


def fixture_corpus() -> DocumentCorpus:
    return load_corpus_file(CORPUS_FIXTURE)


def fixture_citation() -> dict[str, object]:
    citation = load_citation_payload_file(DRIFT_FIXTURE)
    assert isinstance(citation, dict)
    return citation


def second_citation() -> dict[str, object]:
    payload = json.loads(ALL_VALID_FIXTURE.read_text(encoding="utf-8"))
    citation = payload["items"][1]["citation"]
    assert isinstance(citation, dict)
    return citation


def citation_for(
    document: Document,
    *,
    start: int,
    end: int,
) -> dict[str, object]:
    return {
        "document_id": document.document_id,
        "document_hash": document.content_hash,
        "document_version": document.version_id,
        "start": start,
        "end": end,
        "quote": document.text[start:end],
    }


def test_forward_fixture_citation_moves_from_0_2_to_1_3() -> None:
    corpus = fixture_corpus()
    result = check_citation_drift(
        corpus,
        fixture_citation(),
        source_ordinal=0,
        target_ordinal=1,
        expected_snapshot_id=SNAPSHOT,
    )
    assert result.snapshot_id == SNAPSHOT
    assert result.source_ordinal == 0
    assert result.target_ordinal == 1
    assert result.source_verified is True
    assert result.source_status is VerificationStatus.EXACT_MATCH
    assert result.source_reason_code == "exact_source_match"
    assert result.drift == "moved"
    assert result.ambiguous_lower_bound is False
    assert len(result.target_matches) == 1
    match = result.target_matches[0]
    assert (match.start, match.end) == (1, 3)
    assert match.status is VerificationStatus.EXACT_MATCH
    assert match.reason_code == "exact_source_match"


def test_reverse_fixture_citation_is_ambiguous_with_two_spans() -> None:
    result = check_citation_drift(
        fixture_corpus(),
        second_citation(),
        source_ordinal=1,
        target_ordinal=0,
        expected_snapshot_id=SNAPSHOT,
    )
    assert result.source_verified is True
    assert result.drift == "ambiguous"
    assert result.ambiguous_lower_bound is True
    assert [(match.start, match.end) for match in result.target_matches] == [(0, 2), (1, 3)]
    assert all(
        match.status is VerificationStatus.EXACT_MATCH and match.reason_code == "exact_source_match"
        for match in result.target_matches
    )


def test_equal_text_under_distinct_versions_can_be_unchanged() -> None:
    source = Document(document_id="A", version_id="v1", text="aa")
    target = Document(document_id="A", version_id="v2", text="aa")
    corpus = DocumentCorpus((source, target))
    citation = citation_for(source, start=0, end=2)
    result = check_citation_drift(
        corpus,
        citation,
        source_ordinal=0,
        target_ordinal=1,
        expected_snapshot_id=corpus.snapshot_id,
    )
    assert result.drift == "unchanged"
    assert result.ambiguous_lower_bound is False
    assert len(result.target_matches) == 1
    assert (result.target_matches[0].start, result.target_matches[0].end) == (0, 2)


def test_absent_target_has_no_spans() -> None:
    source = Document(document_id="A", version_id="v1", text="aaaa")
    target = Document(document_id="A", version_id="v2", text="bbbb")
    corpus = DocumentCorpus((source, target))
    result = check_citation_drift(
        corpus,
        citation_for(source, start=0, end=2),
        source_ordinal=0,
        target_ordinal=1,
        expected_snapshot_id=corpus.snapshot_id,
    )
    assert result.source_verified is True
    assert result.drift == "absent"
    assert result.ambiguous_lower_bound is False
    assert result.target_matches == ()


def test_unicode_combining_and_crlf_offsets_are_preserved() -> None:
    quote = "e\u0301e\u0301\r\n😀"
    source = Document(document_id="A", version_id="v1", text=quote)
    target = Document(
        document_id="A",
        version_id="v2",
        text="prefix " + quote + " suffix",
    )
    corpus = DocumentCorpus((source, target))
    result = check_citation_drift(
        corpus,
        {
            "document_id": "A",
            "document_hash": source.content_hash,
            "document_version": "v1",
            "start": 0,
            "end": len(quote),
            "quote": quote,
        },
        source_ordinal=0,
        target_ordinal=1,
        expected_snapshot_id=corpus.snapshot_id,
    )
    assert result.source_verified is True
    assert result.drift == "moved"
    assert [match.start for match in result.target_matches] == [7]
    assert [match.end for match in result.target_matches] == [7 + len(quote)]
    assert str(result.to_dict()).find(quote) == -1


def test_bounded_iteration_consumes_only_two_target_matches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = Document(document_id="A", version_id="v1", text="aa")
    target = Document(document_id="A", version_id="v2", text="aaaa")
    corpus = DocumentCorpus((source, target))
    citation = citation_for(source, start=0, end=2)
    consumed: list[int] = []

    def iterator(document: Document, quote: str):
        assert document is target
        for start in (0, 1):
            consumed.append(start)
            yield Citation(
                document_id=target.document_id,
                document_hash=target.content_hash,
                document_version=target.version_id,
                start=start,
                end=start + len(quote),
                quote=quote,
            )
        raise AssertionError("third target match must not be consumed")

    monkeypatch.setattr(drift_module, "iter_literal_citations", iterator)
    result = check_citation_drift(
        corpus,
        citation,
        source_ordinal=0,
        target_ordinal=1,
        expected_snapshot_id=corpus.snapshot_id,
    )
    assert consumed == [0, 1]
    assert result.drift == "ambiguous"
    assert result.ambiguous_lower_bound is True
    assert [(match.start, match.end) for match in result.target_matches] == [
        (0, 2),
        (1, 3),
    ]


@pytest.mark.parametrize(
    ("mutation", "expected_status", "expected_reason"),
    [
        (
            {"quote": "bb"},
            VerificationStatus.QUOTE_MISMATCH,
            "quoted_text_differs_from_source",
        ),
        (
            {"document_id": "WRONG"},
            VerificationStatus.DOCUMENT_NOT_FOUND,
            "document_id_mismatch",
        ),
        (
            {"missing_hash": True},
            VerificationStatus.MALFORMED_CITATION,
            "missing_field",
        ),
    ],
    ids=["changed-quote", "wrong-identity", "missing-hash"],
)
def test_source_failure_preserves_status_and_skips_target_search(
    monkeypatch: pytest.MonkeyPatch,
    mutation: dict[str, object],
    expected_status: VerificationStatus,
    expected_reason: str,
) -> None:
    citation = fixture_citation()
    if mutation.get("missing_hash"):
        del citation["document_hash"]
    else:
        citation.update(mutation)
    called = False

    def forbidden(*args: object, **kwargs: object) -> object:
        nonlocal called
        called = True
        raise AssertionError("target search must not run after source failure")

    monkeypatch.setattr(drift_module, "iter_literal_citations", forbidden)
    result = check_citation_drift(
        fixture_corpus(),
        citation,
        source_ordinal=0,
        target_ordinal=1,
        expected_snapshot_id=SNAPSHOT,
    )
    assert result.source_verified is False
    assert result.source_status is expected_status
    assert result.source_reason_code == expected_reason
    assert result.drift is None
    assert result.ambiguous_lower_bound is False
    assert result.target_matches == ()
    assert called is False


def test_stale_snapshot_is_rejected() -> None:
    with pytest.raises(RetrievalValidationError):
        check_citation_drift(
            fixture_corpus(),
            fixture_citation(),
            source_ordinal=0,
            target_ordinal=1,
            expected_snapshot_id="0" * 64,
        )


@pytest.mark.parametrize(
    ("source_ordinal", "target_ordinal"),
    [
        (True, 1),
        (0, False),
        (-1, 1),
        (0, 3),
        (0, 0),
        (0, 2),
    ],
    ids=[
        "bool-source",
        "bool-target",
        "negative-source",
        "target-out-of-range",
        "same-ordinal",
        "different-identity-B",
    ],
)
def test_invalid_ordinals_and_wrong_document_identity_are_rejected(
    source_ordinal: object,
    target_ordinal: object,
) -> None:
    with pytest.raises(RetrievalValidationError):
        check_citation_drift(
            fixture_corpus(),
            fixture_citation(),
            source_ordinal=source_ordinal,  # type: ignore[arg-type]
            target_ordinal=target_ordinal,  # type: ignore[arg-type]
            expected_snapshot_id=SNAPSHOT,
        )


def test_same_document_version_label_is_rejected() -> None:
    source = Document(document_id="A", version_id="v1", text="aa")
    target = Document(document_id="A", version_id="v2", text="aa")
    corpus = DocumentCorpus((source, target))
    object.__setattr__(target, "version_id", "v1")
    with pytest.raises(RetrievalValidationError):
        check_citation_drift(
            corpus,
            citation_for(source, start=0, end=2),
            source_ordinal=0,
            target_ordinal=1,
            expected_snapshot_id=corpus.snapshot_id,
        )
