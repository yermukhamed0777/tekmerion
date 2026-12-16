"""Deterministically generate Tekmerion's synthetic multilingual benchmark.

The expected labels in this script are authored explicitly and are not computed
by the verifier. Document hashes and valid offsets are computed from the
synthetic text so that the examples are correct by construction.
"""

from __future__ import annotations

import json
from pathlib import Path

from tekmerion import (
    Citation,
    Document,
    EvaluationCase,
    EvaluationDataset,
    VerificationStatus,
    hash_text,
)
from tekmerion.io.json_io import citation_to_envelope, document_to_envelope

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _document(
    document_id: str,
    text: str,
    *,
    title: str,
    language: str,
) -> Document:
    return Document(
        document_id=document_id,
        text=text,
        title=title,
        language=language,
        source_id=f"synthetic-{document_id}",
        source_url=f"https://example.invalid/tekmerion/{document_id}",
    )


def _raw_citation(
    document: Document,
    *,
    citation_id: str,
    start: int,
    end: int,
    quote: str,
    document_hash: str | None = None,
    document_version: str | None = None,
) -> dict[str, object]:
    citation: dict[str, object] = {
        "citation_id": citation_id,
        "document_id": document.document_id,
        "document_hash": document_hash or document.content_hash,
        "start": start,
        "end": end,
        "quote": quote,
    }
    if document_version is not None:
        citation["document_version"] = document_version
    return citation


def _citation_for_quote(
    document: Document,
    quote: str,
    *,
    citation_id: str,
    occurrence: str = "first",
    **overrides: object,
) -> dict[str, object]:
    if occurrence == "first":
        start = document.text.index(quote)
    elif occurrence == "last":
        start = document.text.rindex(quote)
    else:
        raise ValueError("occurrence must be 'first' or 'last'.")
    citation = _raw_citation(
        document,
        citation_id=citation_id,
        start=start,
        end=start + len(quote),
        quote=quote,
    )
    citation.update(overrides)
    return citation


def _case(
    case_id: str,
    category: str,
    expected_status: VerificationStatus,
    document: Document | None,
    citation: object,
) -> EvaluationCase:
    return EvaluationCase(
        case_id=case_id,
        category=category,
        expected_accept=expected_status is VerificationStatus.EXACT_MATCH,
        expected_status=expected_status,
        document=document,
        citation=citation,
    )


def build_dataset() -> EvaluationDataset:
    en = _document(
        "synthetic-en-water",
        "Water freezes at 0°C under standard conditions.",
        title="Synthetic English note",
        language="en",
    )
    ru = _document(
        "synthetic-ru-water",
        "Вода замерзает при 0 °C при стандартных условиях.",
        title="Синтетическая заметка на русском языке",
        language="ru",
    )
    kk = _document(
        "synthetic-kk-water",
        "Су 0 °C-та қалыпты жағдайда тоңады.",
        title="Синтетикалық қазақша жазба",
        language="kk",
    )
    mixed = _document(
        "synthetic-mixed-language",
        "The term «интерференция» (interference) appears in this mixed-language note.",
        title="Synthetic mixed-language note",
        language="en, ru, kk",
    )
    combining = _document(
        "synthetic-nfd-combining",
        "Re\u0301sume\u0301: plain ASCII plus combining marks.",
        title="Synthetic NFD combining-mark note",
        language="fr",
    )
    repeated = _document(
        "synthetic-en-repeated",
        "Repeat: alpha. Again: alpha.",
        title="Synthetic repeated quotation note",
        language="en",
    )
    nfc = _document(
        "synthetic-nfc-form",
        "Résumé: NFC form.",
        title="Synthetic NFC note",
        language="fr",
    )

    exact_cases: list[EvaluationCase] = [
        _case(
            "exact_english",
            "exact_match",
            VerificationStatus.EXACT_MATCH,
            en,
            _citation_for_quote(en, "Water freezes at 0°", citation_id="cite-en-01"),
        ),
        _case(
            "exact_russian",
            "exact_match",
            VerificationStatus.EXACT_MATCH,
            ru,
            _citation_for_quote(ru, "Вода замерзает при 0 °C", citation_id="cite-ru-01"),
        ),
        _case(
            "exact_kazakh",
            "exact_match",
            VerificationStatus.EXACT_MATCH,
            kk,
            _citation_for_quote(
                kk,
                "0 °C-та қалыпты жағдайда",
                citation_id="cite-kk-01",
            ),
        ),
        _case(
            "exact_mixed_language_punctuation",
            "exact_match",
            VerificationStatus.EXACT_MATCH,
            mixed,
            _citation_for_quote(
                mixed,
                "«интерференция» (interference)",
                citation_id="cite-mixed-01",
            ),
        ),
        _case(
            "exact_combining_marks",
            "exact_match",
            VerificationStatus.EXACT_MATCH,
            combining,
            _citation_for_quote(
                combining,
                "Re\u0301sume\u0301",
                citation_id="cite-combining-01",
            ),
        ),
        _case(
            "exact_repeated_quotation_last_occurrence",
            "exact_match",
            VerificationStatus.EXACT_MATCH,
            repeated,
            _citation_for_quote(
                repeated,
                "alpha",
                occurrence="last",
                citation_id="cite-repeated-01",
            ),
        ),
        _case(
            "exact_nfc_form",
            "exact_match",
            VerificationStatus.EXACT_MATCH,
            nfc,
            _citation_for_quote(nfc, "Résumé", citation_id="cite-nfc-01"),
        ),
    ]

    wrong_case = _raw_citation(
        en,
        citation_id="cite-quote-01",
        start=0,
        end=19,
        quote="water freezes at 0°",
    )
    normalized_quote = "Re\u0301sume\u0301"
    normalization_mismatch = _raw_citation(
        nfc,
        citation_id="cite-quote-02",
        start=0,
        end=len("Résumé"),
        quote=normalized_quote,
    )
    quote_cases = [
        _case(
            "quote_wrong_case",
            "quote_mismatch",
            VerificationStatus.QUOTE_MISMATCH,
            en,
            wrong_case,
        ),
        _case(
            "quote_normalization_difference",
            "quote_mismatch",
            VerificationStatus.QUOTE_MISMATCH,
            nfc,
            normalization_mismatch,
        ),
    ]

    negative_start = _raw_citation(en, citation_id="cite-span-01", start=-1, end=5, quote="Water")
    reversed_span = _raw_citation(en, citation_id="cite-span-02", start=10, end=5, quote="Water")
    out_of_range = _raw_citation(en, citation_id="cite-span-03", start=0, end=1000, quote="Water")
    zero_length = _raw_citation(en, citation_id="cite-span-04", start=5, end=5, quote="x")
    negative_end = _raw_citation(en, citation_id="cite-span-05", start=0, end=-1, quote="Water")
    invalid_span_cases = [
        _case(
            "span_negative_start",
            "invalid_span",
            VerificationStatus.INVALID_SPAN,
            en,
            negative_start,
        ),
        _case("span_reversed", "invalid_span", VerificationStatus.INVALID_SPAN, en, reversed_span),
        _case(
            "span_out_of_range", "invalid_span", VerificationStatus.INVALID_SPAN, en, out_of_range
        ),
        _case("span_zero_length", "invalid_span", VerificationStatus.INVALID_SPAN, en, zero_length),
        _case(
            "span_negative_end", "invalid_span", VerificationStatus.INVALID_SPAN, en, negative_end
        ),
    ]

    old_text = "Water freezes at 0°C."
    old_hash = hash_text(old_text)
    version_hash = _raw_citation(
        en,
        citation_id="cite-version-01",
        start=0,
        end=5,
        quote="Water",
        document_hash=old_hash,
    )
    version_label = _raw_citation(
        en,
        citation_id="cite-version-02",
        start=0,
        end=5,
        quote="Water",
        document_version="0",
    )
    version_cases = [
        _case(
            "version_old_hash",
            "version_mismatch",
            VerificationStatus.VERSION_MISMATCH,
            en,
            version_hash,
        ),
        _case(
            "version_label",
            "version_mismatch",
            VerificationStatus.VERSION_MISMATCH,
            en,
            version_label,
        ),
    ]

    missing_document_citation = _citation_for_quote(
        en,
        "Water",
        citation_id="cite-missing-doc-01",
    )
    document_cases = [
        _case(
            "document_not_supplied",
            "document_not_found",
            VerificationStatus.DOCUMENT_NOT_FOUND,
            None,
            missing_document_citation,
        ),
        _case(
            "document_id_mismatch",
            "document_not_found",
            VerificationStatus.DOCUMENT_NOT_FOUND,
            ru,
            _citation_for_quote(en, "Water", citation_id="cite-missing-doc-02"),
        ),
    ]

    base_citation = _citation_for_quote(en, "Water", citation_id="cite-malformed-01")
    missing_quote = dict(base_citation)
    missing_quote.pop("quote")
    bool_offset = _citation_for_quote(en, "Water", citation_id="cite-malformed-02")
    bool_offset["start"] = True
    bad_hash = _citation_for_quote(
        en,
        "Water",
        citation_id="cite-malformed-03",
        document_hash="abc",
    )
    empty_quote = _raw_citation(en, citation_id="cite-malformed-04", start=0, end=0, quote="")
    unknown_field = _citation_for_quote(en, "Water", citation_id="cite-malformed-05")
    unknown_field["unexpected"] = "not part of the citation format"
    malformed_cases = [
        _case(
            "malformed_missing_quote",
            "malformed_citation",
            VerificationStatus.MALFORMED_CITATION,
            en,
            missing_quote,
        ),
        _case(
            "malformed_boolean_offset",
            "malformed_citation",
            VerificationStatus.MALFORMED_CITATION,
            en,
            bool_offset,
        ),
        _case(
            "malformed_hash_format",
            "malformed_citation",
            VerificationStatus.MALFORMED_CITATION,
            en,
            bad_hash,
        ),
        _case(
            "malformed_empty_quote",
            "malformed_citation",
            VerificationStatus.MALFORMED_CITATION,
            en,
            empty_quote,
        ),
        _case(
            "malformed_unknown_field",
            "malformed_citation",
            VerificationStatus.MALFORMED_CITATION,
            en,
            unknown_field,
        ),
        _case(
            "malformed_not_an_object",
            "malformed_citation",
            VerificationStatus.MALFORMED_CITATION,
            en,
            "not-an-object",
        ),
    ]

    cases = (
        exact_cases
        + quote_cases
        + invalid_span_cases
        + version_cases
        + document_cases
        + malformed_cases
    )
    return EvaluationDataset(
        name="Synthetic multilingual citation benchmark",
        description=(
            "Small authored multilingual fixture and benchmark. It tests "
            "implementation behavior, not real-world factual accuracy. Documents, "
            "URLs, and metadata are synthetic; .invalid URLs are never fetched."
        ),
        cases=tuple(cases),
    )


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def main() -> None:
    dataset = build_dataset()
    _write_json(
        PROJECT_ROOT / "datasets" / "synthetic" / "citation_benchmark.json",
        dataset.to_dict(),
    )

    document = Document(
        document_id="example-water",
        text="Water freezes at 0°C under standard conditions.",
        title="Synthetic water example",
        language="en",
        source_id="synthetic-example-water",
        source_url="https://example.invalid/tekmerion/example-water",
    )
    citation = Citation(
        citation_id="example-citation",
        document_id=document.document_id,
        document_hash=document.content_hash,
        start=0,
        end=19,
        quote="Water freezes at 0°",
    )
    _write_json(
        PROJECT_ROOT / "examples" / "fixtures" / "water_document.json",
        document_to_envelope(document),
    )
    _write_json(
        PROJECT_ROOT / "examples" / "fixtures" / "water_citation.json",
        citation_to_envelope(citation),
    )
    print(f"Wrote synthetic benchmark with {len(dataset.cases)} cases and example fixtures.")


if __name__ == "__main__":
    main()
