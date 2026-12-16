"""Small internal validation helpers shared by Tekmerion records."""

from __future__ import annotations

from collections.abc import Iterable

from tekmerion.exceptions import ValidationError


def require_non_empty_string(value: object, name: str) -> str:
    """Return a non-empty string without changing its contents."""
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{name} must be a non-empty string.")
    return value


def optional_non_empty_string(value: object, name: str) -> str | None:
    """Return None or validate a non-empty string."""
    if value is None:
        return None
    return require_non_empty_string(value, name)


def validate_string_sequence(
    values: Iterable[str],
    name: str,
    *,
    require_unique: bool = False,
) -> tuple[str, ...]:
    """Validate a sequence of non-empty strings."""
    if isinstance(values, (str, bytes)):
        raise ValidationError(f"{name} must be a sequence of strings, not a single string.")
    try:
        items = tuple(values)
    except TypeError as exc:
        raise ValidationError(f"{name} must be an iterable of strings.") from exc
    for index, item in enumerate(items):
        require_non_empty_string(item, f"{name}[{index}]")
    if require_unique and len(set(items)) != len(items):
        raise ValidationError(f"{name} must not contain duplicate values.")
    return items


def require_non_negative_int(value: object, name: str) -> int:
    """Return an int >= 0, rejecting booleans and non-integers."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{name} must be an integer.")
    if value < 0:
        raise ValidationError(f"{name} must be non-negative.")
    return value


def require_bool(value: object, name: str) -> bool:
    """Return a real bool."""
    if not isinstance(value, bool):
        raise ValidationError(f"{name} must be a boolean.")
    return value
