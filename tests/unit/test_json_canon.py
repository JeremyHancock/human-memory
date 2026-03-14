"""Tests for JSON canonicalization and key validation utilities."""

import pytest

from human_memory.utils.json_canon import (
    CanonicalizationError,
    canonicalize,
    canonical_size_bytes,
    validate_key,
    validate_metadata,
)


class TestCanonicalize:
    def test_sorted_keys(self):
        result = canonicalize({"b": 2, "a": 1})
        assert result == '{"a":1,"b":2}'

    def test_nested_sorted_keys(self):
        result = canonicalize({"z": {"b": 2, "a": 1}, "a": 0})
        assert result == '{"a":0,"z":{"a":1,"b":2}}'

    def test_compact_separators(self):
        result = canonicalize({"key": "value"})
        assert " " not in result

    def test_unicode_preserved(self):
        result = canonicalize({"emoji": "hello 🌍"})
        assert "🌍" in result

    def test_nan_rejected(self):
        with pytest.raises(CanonicalizationError):
            canonicalize(float("nan"))

    def test_infinity_rejected(self):
        with pytest.raises(CanonicalizationError):
            canonicalize(float("inf"))

    def test_negative_infinity_rejected(self):
        with pytest.raises(CanonicalizationError):
            canonicalize(float("-inf"))

    def test_null_value(self):
        assert canonicalize(None) == "null"

    def test_array(self):
        assert canonicalize([3, 1, 2]) == "[3,1,2]"

    def test_string(self):
        assert canonicalize("hello") == '"hello"'

    def test_empty_object(self):
        assert canonicalize({}) == "{}"

    def test_deterministic(self):
        obj = {"c": 3, "a": 1, "b": 2}
        assert canonicalize(obj) == canonicalize(obj)


class TestCanonicalSizeBytes:
    def test_returns_tuple(self):
        canonical, size = canonical_size_bytes({"key": "value"})
        assert isinstance(canonical, str)
        assert isinstance(size, int)

    def test_utf8_size(self):
        canonical, size = canonical_size_bytes({"emoji": "🌍"})
        assert size == len(canonical.encode("utf-8"))
        assert size > len(canonical)  # multibyte char


class TestValidateKey:
    def test_valid_simple(self):
        assert validate_key("test/hello") is None

    def test_valid_with_hyphens(self):
        assert validate_key("my-project/config") is None

    def test_valid_with_underscores(self):
        assert validate_key("my_project/config") is None

    def test_valid_numeric_start(self):
        assert validate_key("123/test") is None

    def test_valid_min_length(self):
        assert validate_key("abc") is None

    def test_valid_max_length(self):
        assert validate_key("a" * 128) is None

    def test_empty(self):
        assert validate_key("") is not None

    def test_too_short(self):
        assert validate_key("ab") is not None

    def test_too_long(self):
        assert validate_key("a" * 129) is not None

    def test_uppercase_rejected(self):
        assert validate_key("Test/Hello") is not None

    def test_spaces_rejected(self):
        assert validate_key("test/ hello") is not None

    def test_consecutive_slashes(self):
        assert validate_key("test//hello") is not None

    def test_starts_with_hyphen(self):
        assert validate_key("-test/hello") is not None

    def test_starts_with_slash(self):
        assert validate_key("/test/hello") is not None

    def test_special_chars_rejected(self):
        assert validate_key("test/hello!") is not None
        assert validate_key("test/hello@world") is not None
        assert validate_key("test/hello world") is not None


class TestValidateMetadata:
    def test_none_is_valid(self):
        assert validate_metadata(None) is None

    def test_empty_dict_is_valid(self):
        assert validate_metadata({}) is None

    def test_primitive_values_valid(self):
        meta = {"str": "hello", "int": 42, "float": 3.14, "bool": True, "null": None}
        assert validate_metadata(meta) is None

    def test_nested_dict_rejected(self):
        assert validate_metadata({"nested": {"a": 1}}) is not None

    def test_list_value_rejected(self):
        assert validate_metadata({"list": [1, 2, 3]}) is not None

    def test_nan_in_metadata_rejected(self):
        assert validate_metadata({"val": float("nan")}) is not None

    def test_infinity_in_metadata_rejected(self):
        assert validate_metadata({"val": float("inf")}) is not None

    def test_size_limit(self):
        huge_meta = {"key": "x" * 2048}
        assert validate_metadata(huge_meta) is not None
