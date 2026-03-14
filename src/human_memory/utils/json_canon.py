"""JSON canonicalization and key validation utilities."""

import json
import re
from typing import Any

KEY_PATTERN = re.compile(r"^[a-z0-9][a-z0-9/_-]{2,127}$")
CONSECUTIVE_SLASHES = re.compile(r"//")


class CanonicalizationError(Exception):
    """Raised when a value cannot be canonicalized (e.g., NaN, Infinity)."""


def canonicalize(value: Any) -> str:
    """Canonicalize a JSON-serializable value.

    Returns the canonical JSON string with sorted keys, compact separators,
    no ASCII escaping, and NaN/Infinity rejection.

    Raises CanonicalizationError if the value contains NaN or Infinity.
    """
    try:
        return json.dumps(
            value,
            separators=(",", ":"),
            sort_keys=True,
            ensure_ascii=False,
            allow_nan=False,
        )
    except ValueError as e:
        raise CanonicalizationError(str(e)) from e


def canonical_size_bytes(value: Any) -> tuple[str, int]:
    """Canonicalize and return (canonical_json, size_in_bytes)."""
    canonical = canonicalize(value)
    return canonical, len(canonical.encode("utf-8"))


def validate_key(key: str) -> str | None:
    """Validate a memory key against the allowed pattern.

    Returns None if valid, or an error message string if invalid.
    """
    if not key:
        return "Key must not be empty"
    if len(key) < 3:
        return f"Key must be at least 3 characters, got {len(key)}"
    if len(key) > 128:
        return f"Key must be at most 128 characters, got {len(key)}"
    if CONSECUTIVE_SLASHES.search(key):
        return "Key must not contain consecutive slashes"
    if not KEY_PATTERN.match(key):
        return (
            "Key must match pattern: lowercase alphanumeric, hyphens, "
            "underscores, and forward slashes. Must start with a letter or digit."
        )
    return None


def validate_metadata(metadata: dict[str, Any] | None) -> str | None:
    """Validate metadata: primitive values only, max 2 KB serialized.

    Returns None if valid, or an error message string if invalid.
    """
    if metadata is None:
        return None

    if not isinstance(metadata, dict):
        return "Metadata must be a JSON object"

    # Check primitive values only
    for k, v in metadata.items():
        if not isinstance(k, str):
            return f"Metadata keys must be strings, got {type(k).__name__}"
        if not isinstance(v, (str, int, float, bool, type(None))):
            return (
                f"Metadata values must be primitives (string, number, boolean, null), "
                f"got {type(v).__name__} for key '{k}'"
            )
        # Reject NaN/Infinity in metadata floats
        if isinstance(v, float) and (v != v or v == float("inf") or v == float("-inf")):
            return f"Metadata value for key '{k}' contains NaN or Infinity"

    # Check serialized size
    try:
        serialized = json.dumps(metadata, separators=(",", ":"), sort_keys=True)
    except (TypeError, ValueError) as e:
        return f"Metadata serialization failed: {e}"

    size = len(serialized.encode("utf-8"))
    if size > 2048:
        return f"Metadata exceeds 2 KB limit ({size} bytes)"

    return None
