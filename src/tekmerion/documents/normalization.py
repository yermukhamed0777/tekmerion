"""Read-only Unicode-form diagnostics.

Tekmerion deliberately does not normalize source text. These helpers only
report whether text is already in a Unicode normalization form; they never
alter a document, its hash, or citation offsets.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from tekmerion.exceptions import ValidationError


@dataclass(frozen=True)
class NormalizationInfo:
    """Whether text is already NFC or NFD and whether normalization changes it."""

    is_nfc: bool
    is_nfd: bool
    nfc_equals_original: bool
    nfd_equals_original: bool


def _require_text(text: object) -> str:
    if not isinstance(text, str):
        raise ValidationError("text must be a string.")
    return text


def is_nfc(text: str) -> bool:
    """Return whether ``text`` is already in Unicode NFC."""
    return unicodedata.is_normalized("NFC", _require_text(text))


def is_nfd(text: str) -> bool:
    """Return whether ``text`` is already in Unicode NFD."""
    return unicodedata.is_normalized("NFD", _require_text(text))


def normalization_info(text: str) -> NormalizationInfo:
    """Describe normalization without changing or returning normalized copies."""
    value = _require_text(text)
    nfc = unicodedata.normalize("NFC", value)
    nfd = unicodedata.normalize("NFD", value)
    return NormalizationInfo(
        is_nfc=unicodedata.is_normalized("NFC", value),
        is_nfd=unicodedata.is_normalized("NFD", value),
        nfc_equals_original=nfc == value,
        nfd_equals_original=nfd == value,
    )
