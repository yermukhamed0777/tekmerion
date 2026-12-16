"""Deterministic content hashing conventions."""

from __future__ import annotations

import hashlib
import re

from tekmerion.exceptions import DocumentValidationError

HASH_ALGORITHM = "sha256"
SHA256_HEX_LENGTH = 64
HASH_ENCODING_CONVENTION = (
    "SHA-256 over the UTF-8 bytes of the original text; no Unicode "
    "normalization, newline conversion, or BOM removal is applied."
)
_SHA256_HEX = re.compile(r"^[0-9a-fA-F]{64}$")


def encode_text_utf8(text: object) -> bytes:
    """Encode a Python string exactly as UTF-8, rejecting invalid Unicode."""
    if not isinstance(text, str):
        raise DocumentValidationError("text must be a string.")
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise DocumentValidationError(
            "text contains a Unicode code point that cannot be represented in "
            "UTF-8 (for example, a lone surrogate)."
        ) from exc


def hash_text(text: object) -> str:
    """Return the lowercase SHA-256 hex digest of the original UTF-8 text."""
    return hashlib.sha256(encode_text_utf8(text)).hexdigest()


def is_sha256_hex(value: object) -> bool:
    """Return True only for a 64-character hexadecimal SHA-256 string."""
    return isinstance(value, str) and bool(_SHA256_HEX.fullmatch(value))
