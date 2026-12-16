"""Verify a citation against an immutable synthetic document."""

from __future__ import annotations

from tekmerion import Citation, CitationVerifier, Document


def main() -> None:
    document = Document(
        document_id="example-001",
        text="Water freezes at 0°C under standard conditions.",
        title="Synthetic example",
        language="en",
    )
    quote = "Water freezes at 0°"
    start = document.text.index(quote)
    citation = Citation(
        citation_id="example-citation",
        document_id=document.document_id,
        document_hash=document.content_hash,
        start=start,
        end=start + len(quote),
        quote=quote,
    )
    result = CitationVerifier().verify(document=document, citation=citation)

    print(f"Document hash: {document.content_hash}")
    print(f"Quote length (Unicode code points): {len(quote)}")
    print(f"Span: [{start}, {start + len(quote)})")
    print(f"Status: {result.status.value}")
    print(f"Reason: {result.reason_code}")
    print(f"Quote matches source: {result.quote_matches_source}")
    print(result.message)


if __name__ == "__main__":
    main()
