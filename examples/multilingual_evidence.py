"""Check exact Unicode source spans in Russian, Kazakh, and mixed text.

This example demonstrates deterministic Unicode span handling only. It does
not perform or claim multilingual semantic reasoning.
"""

from __future__ import annotations

from tekmerion import Citation, CitationVerifier, Document
from tekmerion.documents.normalization import normalization_info


def verify_quote(
    document_id: str,
    text: str,
    quote: str,
    language: str,
) -> None:
    document = Document(
        document_id=document_id,
        text=text,
        language=language,
    )
    start = document.text.index(quote)
    citation = Citation(
        citation_id=f"citation-{document_id}",
        document_id=document.document_id,
        document_hash=document.content_hash,
        start=start,
        end=start + len(quote),
        quote=quote,
    )
    result = CitationVerifier().verify(document=document, citation=citation)
    print(f"{language}: start={start}, end={start + len(quote)}, status={result.status.value}")


def main() -> None:
    print("Deterministic Unicode citation checks (not semantic reasoning):")
    verify_quote(
        "ru-example",
        "Вода замерзает при 0 °C при стандартных условиях.",
        "Вода замерзает при 0 °C",
        "ru",
    )
    verify_quote(
        "kk-example",
        "Су 0 °C-та қалыпты жағдайда тоңады.",
        "0 °C-та қалыпты жағдайда",
        "kk",
    )
    verify_quote(
        "kk-punctuation-example",
        "«Су» — 0 °C-та қалыпты жағдайда тоңады.",
        "«Су» — 0 °C-та қалыпты жағдайда",
        "kk",
    )
    verify_quote(
        "mixed-example",
        "The term «интерференция» (interference) appears in this mixed-language note.",
        "«интерференция» (interference)",
        "en, ru",
    )

    nfd_text = "Re\u0301sume\u0301: combining marks are code points."
    info = normalization_info(nfd_text)
    print("NFD combining-mark source:")
    print(f"  is_nfc={info.is_nfc}, is_nfd={info.is_nfd}")
    verify_quote("nfd-example", nfd_text, "Re\u0301sume\u0301", "fr")
    print("No normalization was applied to the source or quote.")


if __name__ == "__main__":
    main()
