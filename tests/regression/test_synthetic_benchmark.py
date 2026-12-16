"""Regression checks for the authored synthetic multilingual benchmark."""

from __future__ import annotations

import json
from importlib import metadata
from pathlib import Path

from tekmerion import VerificationStatus, run_evaluation
from tekmerion.io.json_io import load_evaluation_dataset_file

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BENCHMARK = PROJECT_ROOT / "datasets" / "synthetic" / "citation_benchmark.json"
WATER_DOCUMENT = PROJECT_ROOT / "examples" / "fixtures" / "water_document.json"
WATER_CITATION = PROJECT_ROOT / "examples" / "fixtures" / "water_citation.json"


def test_synthetic_benchmark_all_expected() -> None:
    dataset = load_evaluation_dataset_file(BENCHMARK)
    report = run_evaluation(dataset)
    assert report.all_cases_as_expected is True
    overall = report.metrics.overall
    assert overall.total_cases == 24
    assert overall.accepted_cases == 7
    assert overall.rejected_cases == 17
    assert overall.exact_match_successes == 7
    assert overall.expected_rejection_successes == 17
    assert overall.unexpected_acceptances == 0
    assert overall.unexpected_rejections == 0
    assert overall.status_matches == 24
    assert overall.status_mismatches == 0
    assert overall.precision == 1.0
    assert overall.recall == 1.0


def test_synthetic_benchmark_per_category_expectations() -> None:
    report = run_evaluation(load_evaluation_dataset_file(BENCHMARK))
    by_category = {category.category: category.metrics for category in report.metrics.per_category}
    expected_counts = {
        "document_not_found": 2,
        "exact_match": 7,
        "invalid_span": 5,
        "malformed_citation": 6,
        "quote_mismatch": 2,
        "version_mismatch": 2,
    }
    assert {
        category: metrics.total_cases for category, metrics in by_category.items()
    } == expected_counts
    for category, metrics in by_category.items():
        if category == "exact_match":
            assert metrics.precision == 1.0
            assert metrics.recall == 1.0
        else:
            assert metrics.precision is None
            assert metrics.recall is None


def test_multilingual_and_unicode_case_names_are_present() -> None:
    report = run_evaluation(load_evaluation_dataset_file(BENCHMARK))
    by_id = {result.case_id: result for result in report.case_results}
    for case_id in (
        "exact_english",
        "exact_russian",
        "exact_kazakh",
        "exact_mixed_language_punctuation",
        "exact_combining_marks",
        "exact_repeated_quotation_last_occurrence",
        "quote_normalization_difference",
        "version_old_hash",
        "document_not_supplied",
        "span_negative_start",
        "malformed_boolean_offset",
    ):
        assert case_id in by_id
    assert by_id["exact_russian"].actual_status is VerificationStatus.EXACT_MATCH
    assert by_id["exact_kazakh"].actual_status is VerificationStatus.EXACT_MATCH
    assert (
        by_id["quote_normalization_difference"].actual_status is VerificationStatus.QUOTE_MISMATCH
    )
    assert by_id["version_old_hash"].actual_status is VerificationStatus.VERSION_MISMATCH
    assert by_id["span_negative_start"].actual_status is VerificationStatus.INVALID_SPAN
    assert by_id["malformed_boolean_offset"].actual_status is VerificationStatus.MALFORMED_CITATION


def test_benchmark_claims_are_clearly_synthetic() -> None:
    raw = json.loads(BENCHMARK.read_text(encoding="utf-8"))
    assert "not real-world factual accuracy" in raw["description"]
    documents = [case["document"] for case in raw["cases"] if isinstance(case["document"], dict)]
    assert documents
    assert all(
        document["source_url"].startswith("https://example.invalid/") for document in documents
    )


def test_example_cli_fixtures_verify_exactly() -> None:
    from tekmerion import CitationVerifier
    from tekmerion.io.json_io import (
        load_citation_payload_file,
        load_document_file,
    )

    document = load_document_file(WATER_DOCUMENT)
    citation = load_citation_payload_file(WATER_CITATION)
    result = CitationVerifier().verify(document=document, citation=citation)
    assert result.status is VerificationStatus.EXACT_MATCH


def test_runtime_distribution_has_no_required_provider_dependency() -> None:
    requirements = metadata.requires("tekmerion") or []
    runtime_requirements = [
        requirement for requirement in requirements if "extra ==" not in requirement
    ]
    assert runtime_requirements == []
