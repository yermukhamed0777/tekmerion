"""Regression tests for the dev-only external-document evaluation harness.

The harness is not part of the shipped package; it is loaded from
``dev/harness`` so its case generation, classification, bounds checks and exit
status are covered by the normal test suite.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
HARNESS_PATH = PROJECT_ROOT / "dev" / "harness" / "evaluate_external_documents.py"


def _load_harness() -> ModuleType:
    spec = importlib.util.spec_from_file_location("tekmerion_external_harness", HARNESS_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


harness = _load_harness()


def _source(text: str, doc_id: str = "doc", language: str = "en") -> dict:
    return {"id": doc_id, "text": text, "language": language}


def test_find_window_stays_within_length_bounds_for_long_paragraphs() -> None:
    # A document without sentence or line breaks inside the window used to
    # produce quotes longer than 400 characters, which make_cases then dropped.
    text = "word " * 600
    for offset in (0, 1, 100, 500, 1500, 2500, len(text) - 1):
        start, end = harness.find_window(text, offset)
        assert 40 <= end - start <= 400
        assert start <= offset < end


def test_find_window_handles_newline_heavy_text() -> None:
    text = ("a" * 90 + "\n") * 40
    for offset in (5, 95, 400, 1000, len(text) - 3):
        start, end = harness.find_window(text, offset)
        assert 40 <= end - start <= 400
        assert start <= offset < end


def test_find_window_short_document_returns_whole_text() -> None:
    assert harness.find_window("short text", 3) == (0, 10)
    assert harness.find_window("x" * 40, 39) == (0, 40)


def test_find_window_empty_document_raises() -> None:
    with pytest.raises(ValueError, match="empty document"):
        harness.find_window("", 0)


def test_make_cases_covers_document_with_long_paragraphs() -> None:
    text = "word " * 600
    cases = harness.make_cases(_source(text), {"content_hash": "0" * 64}, 12)
    assert cases, "document with long paragraphs must still produce cases"
    assert len({case["case_id"] for case in cases}) == len(cases)
    exact = [case for case in cases if case["expected_status"] == "EXACT_MATCH"]
    assert exact
    for case in exact:
        assert 40 <= len(case["quote"]) <= 400
        assert text[case["start"] : case["end"]] == case["quote"]


def test_make_cases_short_document_has_unique_ids_and_valid_spans() -> None:
    text = "Short document text that is just long enough for one quote."
    cases = harness.make_cases(_source(text), {"content_hash": "0" * 64}, 12)
    assert cases
    assert len({case["case_id"] for case in cases}) == len(cases)
    for case in cases:
        if case["expected_status"] == "EXACT_MATCH":
            assert 40 <= len(case["quote"]) <= 400
        if case["expected_status"] == "QUOTE_MISMATCH" and case["expected_exit"] == 1:
            assert 0 <= case["start"] < case["end"] <= len(text)


def test_make_cases_declares_reason_error_and_bounds_expectations() -> None:
    text = ("Sentence number one is here. " * 60).strip()
    cases = harness.make_cases(_source(text), {"content_hash": "0" * 64}, 12)
    assert cases
    for case in cases:
        status = case["expected_status"]
        if case["expected_exit"] == 2:
            assert case["expected_error_type"] == "RetrievalValidationError"
            assert case["expected_error_contains"]
            assert case["bounds_mode"] == "absent"
            assert case["expected_reason_code"] is None
        else:
            assert case["expected_reason_code"]
            assert case["expected_error_type"] is None
        if status in ("EXACT_MATCH", "QUOTE_MISMATCH"):
            assert case["bounds_mode"] == "declared"
        if status in ("VERSION_MISMATCH", "DOCUMENT_NOT_FOUND"):
            assert case["bounds_mode"] == "absent"


def test_make_cases_adds_crlf_and_astral_cases_when_present() -> None:
    text = ("Line one with emoji \U0001f600 and more words. " * 3 + "\r\n") * 20
    cases = harness.make_cases(_source(text), {"content_hash": "0" * 64}, 12)
    ids = {case["case_id"].split("/", 1)[1] for case in cases}
    assert "line-ending-lf" in ids
    assert "invalid-utf16-inside-surrogate" in ids
    assert "invalid-utf8-inside-character" in ids


def _cli_error(error_type: str = "RetrievalValidationError", message: str = "non-negative"):
    return {
        "exit_code": 2,
        "kind": "tekmerion.cli_error",
        "status": None,
        "reason_code": None,
        "error_type": error_type,
        "error_message": message,
        "bounds": None,
    }


def _case(**overrides) -> dict:
    case = {
        "case_id": "doc/case",
        "expected_status": "INVALID_SPAN",
        "expected_exit": 2,
        "expected_reason_code": None,
        "expected_error_type": "RetrievalValidationError",
        "expected_error_contains": "non-negative",
        "bounds_mode": "absent",
    }
    case.update(overrides)
    return case


def test_classify_exit2_requires_declared_error_class_and_message() -> None:
    case = _case()
    assert harness.classify(case, _cli_error()) == "match"
    assert harness.classify(case, _cli_error(error_type="ValueError")) == "mismatch"
    assert harness.classify(case, _cli_error(message="something else")) == "mismatch"
    wrong_kind = _cli_error()
    wrong_kind["kind"] = "tekmerion.cli_result"
    assert harness.classify(case, wrong_kind) == "mismatch"
    unparsed = _cli_error()
    unparsed["parse_error"] = "not json"
    assert harness.classify(case, unparsed) == "execution_failure"


def test_classify_exit2_exit_code_paths() -> None:
    case = _case()
    accepted = _cli_error()
    accepted["exit_code"] = 0
    assert harness.classify(case, accepted) == "unexpected_acceptance"
    failed = _cli_error()
    failed["exit_code"] = 1
    assert harness.classify(case, failed) == "execution_failure"


def test_classify_status_reason_rejection_and_acceptance() -> None:
    exact = _case(
        expected_status="EXACT_MATCH",
        expected_exit=0,
        expected_reason_code="exact_source_match",
        expected_error_type=None,
        expected_error_contains=None,
        bounds_mode="declared",
    )
    ok = {
        "exit_code": 0,
        "kind": "tekmerion.cli_result",
        "status": "EXACT_MATCH",
        "reason_code": "exact_source_match",
        "error_type": None,
        "error_message": None,
        "bounds": {"start": 0, "end": 10, "unit": "codepoint"},
    }
    assert harness.classify(exact, ok) == "match"

    wrong_status = dict(ok, status="QUOTE_MISMATCH", reason_code="quoted_text_differs_from_source")
    assert harness.classify(exact, wrong_status) == "unexpected_rejection"

    wrong_reason = dict(ok, reason_code="other_reason")
    assert harness.classify(exact, wrong_reason) == "mismatch"

    missing_status = dict(ok, status=None)
    assert harness.classify(exact, missing_status) == "execution_failure"

    mismatch_case = _case(
        expected_status="QUOTE_MISMATCH",
        expected_exit=1,
        expected_reason_code="quoted_text_differs_from_source",
        expected_error_type=None,
        expected_error_contains=None,
        bounds_mode="declared",
    )
    accepted = dict(ok, exit_code=1, status="EXACT_MATCH", reason_code="exact_source_match")
    assert harness.classify(mismatch_case, accepted) == "unexpected_acceptance"
    other = dict(ok, exit_code=1, status="VERSION_MISMATCH", reason_code="document_hash_mismatch")
    assert harness.classify(mismatch_case, other) == "mismatch"


@pytest.mark.parametrize("key", harness.FAILURE_KEYS)
def test_exit_status_fails_on_every_failure_bucket(key: str) -> None:
    summary = {name: [] for name in harness.FAILURE_KEYS}
    summary[key] = [{"case_id": "doc/case"}]
    assert harness.exit_status(summary) == 1


def test_exit_status_zero_only_when_all_buckets_empty() -> None:
    summary = {name: [] for name in harness.FAILURE_KEYS}
    assert harness.exit_status(summary) == 0


def test_extract_cli_error_payload_from_stderr_shape() -> None:
    payload = {
        "schema_version": "1.0",
        "kind": "tekmerion.cli_error",
        "command": "verify-external",
        "error_type": "RetrievalValidationError",
        "message": "start and end offsets must be non-negative.",
    }
    out = harness.extract({"exit_code": 2, "payload": payload}, "codepoint")
    assert out["kind"] == "tekmerion.cli_error"
    assert out["status"] is None
    assert out["error_type"] == "RetrievalValidationError"
    assert out["error_message"] == "start and end offsets must be non-negative."
    assert out["bounds"] is None


def test_extract_selects_bounds_for_declared_unit() -> None:
    payload = {
        "kind": "tekmerion.cli_result",
        "status": "EXACT_MATCH",
        "reason_code": "exact_source_match",
        "bounds": {
            "codepoint": {"start": 1, "end": 5, "unit": "codepoint"},
            "utf8-byte": {"start": 2, "end": 9, "unit": "utf8-byte"},
        },
    }
    out = harness.extract({"exit_code": 0, "payload": payload}, "utf8-byte")
    assert out["bounds"] == {"start": 2, "end": 9, "unit": "utf8-byte"}


def test_default_sources_cover_three_languages_with_unique_ids() -> None:
    ids = [spec["id"] for spec in harness.DEFAULT_SOURCES]
    assert len(ids) == len(set(ids))
    languages = {spec["language"] for spec in harness.DEFAULT_SOURCES}
    assert {"en", "ru", "kk"} <= languages
    for spec in harness.DEFAULT_SOURCES:
        if "wiki" in spec:
            assert spec["wiki"]["site"] and spec["wiki"]["title"]
            assert spec["url"].startswith("https://")


def test_wiki_specs_cache_as_json() -> None:
    spec = {"id": "x", "wiki": {"site": "kk.wikipedia.org", "title": "T"}}
    assert harness.source_cache_path(spec, Path("cache")).name == "x.json"
    plain = {"id": "y", "url": "https://example.invalid/y.txt"}
    assert harness.source_cache_path(plain, Path("cache")).name == "y.txt"


def test_build_report_lists_documents_without_cases() -> None:
    summary = {
        "distinct_documents": 2,
        "documents_with_cases": 1,
        "cases": 1,
        "runs": 2,
        "by_category": {"match": 1},
        "unexpected_acceptance": [],
        "unexpected_rejection": [],
        "execution_failure": [],
        "mismatch": [],
        "nondeterministic": [],
        "bounds_mismatch": [],
        "documents_without_cases": ["empty-doc"],
    }
    manifest = [
        {
            "document_id": "doc-1",
            "language": "en",
            "original_bytes_length": 10,
            "text_length_chars": 10,
            "text_sha256": "a" * 64,
        },
        {
            "document_id": "empty-doc",
            "language": "en",
            "original_bytes_length": 5,
            "text_length_chars": 5,
            "text_sha256": "b" * 64,
        },
    ]
    report = harness.build_report(
        out="out",
        summary=summary,
        docs={},
        manifest=manifest,
        failures=[],
        lang_counts={"en": {"cases": 1, "EXACT_MATCH": 1}},
        unit_counts={"codepoint": {"cases": 1, "EXACT_MATCH": 1}},
        doc_case_counts={"doc-1": 1},
        python="python",
        version="0.1.0.dev0",
        module="tekmerion",
        runs=2,
        per_doc=12,
    )
    assert "Documents with at least one case: **1**" in report
    assert "### documents_without_cases (1)" in report
    assert "`empty-doc`: document loaded but produced no cases" in report
    assert "up to 36 cases per document" in report


def test_every_default_source_carries_a_sha256_pin() -> None:
    import re

    assert len(harness.DEFAULT_SOURCES) == 17
    for spec in harness.DEFAULT_SOURCES:
        pin = spec.get("sha256")
        assert isinstance(pin, str), spec["id"]
        assert re.fullmatch(r"[0-9a-f]{64}", pin), spec["id"]


def test_source_bytes_must_match_the_pin() -> None:
    spec = dict(harness.DEFAULT_SOURCES[0])
    with pytest.raises(ValueError, match="does not match its pinned SHA-256"):
        harness._verify_source_bytes(spec, b"drifted upstream content")


def test_pinned_source_bytes_are_accepted(tmp_path: Path) -> None:
    raw = b"pinned payload"
    spec = {"id": "probe", "sha256": harness.sha256_bytes(raw)}
    harness._verify_source_bytes(spec, raw)


def test_local_fixture_sources_exist_and_match_sha256_pins() -> None:
    assert len(harness.LOCAL_FIXTURE_SOURCES) == 3
    langs = {spec["language"] for spec in harness.LOCAL_FIXTURE_SOURCES}
    assert langs == {"en", "ru", "kk"}
    for spec in harness.LOCAL_FIXTURE_SOURCES:
        loaded = harness.load_source(spec, Path("."), allow_download=False)
        assert loaded["text"]
        assert harness.sha256_bytes(loaded["raw_bytes"]) == spec["sha256"]


def test_offline_replay_fails_closed_on_missing_or_tampered_file(tmp_path: Path) -> None:
    missing = {"id": "missing-doc", "url": "https://example.invalid/m.txt", "sha256": "0" * 64}
    with pytest.raises(FileNotFoundError):
        harness.load_source(missing, tmp_path, allow_download=False)

    good = b"verified offline content"
    cached = tmp_path / "tampered-doc.txt"
    cached.write_bytes(good + b"!")
    spec = {
        "id": "tampered-doc",
        "url": "https://example.invalid/t.txt",
        "sha256": harness.sha256_bytes(good),
    }
    with pytest.raises(ValueError, match="does not match its pinned SHA-256"):
        harness.load_source(spec, tmp_path, allow_download=False)


def test_build_wiki_api_url_supports_oldid_and_disable_limit_report() -> None:
    url = harness.build_wiki_api_url(
        "ru.wikisource.org", "Example", oldid=12345, disable_limit_report=True
    )
    assert "oldid=12345" in url
    assert "disablelimitreport=1" in url
    assert "page=" not in url


def test_fetch_wiki_rejects_unsupported_responses(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Resp:
        def __init__(self, body: bytes) -> None:
            self._body = body

        def read(self) -> bytes:
            return self._body

    monkeypatch.setattr(
        harness.urllib.request, "urlopen", lambda req, timeout=60: _Resp(b"not-json")
    )
    with pytest.raises(RuntimeError, match="non-JSON"):
        harness.fetch_wiki("example.org", "Title")

    monkeypatch.setattr(
        harness.urllib.request,
        "urlopen",
        lambda req, timeout=60: _Resp(b'{"error":{"code":"missingtitle"}}'),
    )
    with pytest.raises(RuntimeError, match="wiki api error"):
        harness.fetch_wiki("example.org", "Title")

    monkeypatch.setattr(
        harness.urllib.request,
        "urlopen",
        lambda req, timeout=60: _Resp(b'{"parse":{"title":"NoText"}}'),
    )
    with pytest.raises(RuntimeError, match="missing parse.text"):
        harness.fetch_wiki("example.org", "Title")


def test_custom_sources_file_loading_and_drift_reporting(tmp_path: Path) -> None:
    doc = tmp_path / "custom.txt"
    raw = b"Custom local document for Tekmerion verification harness testing."
    doc.write_bytes(raw)
    manifest = tmp_path / "sources.json"
    manifest.write_text(
        json.dumps(
            [
                {
                    "id": "custom-1",
                    "title": "Custom 1",
                    "language": "en",
                    "path": str(doc),
                    "url": "local://custom.txt",
                    "sha256": harness.sha256_bytes(raw),
                    "license": "CC0",
                },
                {
                    "id": "custom-drifted",
                    "title": "Custom Drifted",
                    "language": "en",
                    "path": str(doc),
                    "url": "local://custom.txt",
                    "sha256": "f" * 64,
                    "license": "CC0",
                },
            ]
        ),
        encoding="utf-8",
    )
    specs = harness.load_source_specs(sources_file=manifest)
    assert len(specs) == 2
    report = harness.check_live_drift(specs)
    assert report["matched"] == 1
    assert report["drifted"] == 1
    assert report["errors"] == 0
