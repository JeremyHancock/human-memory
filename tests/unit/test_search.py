"""Tests for FTS5 search: content extraction, indexing, search service, namespace isolation."""

import pytest

from human_memory.database import extract_text_from_json
from human_memory.services.memory_service import (
    MemoryOperationError,
    delete_key,
    search,
    store,
)


class TestContentExtraction:
    """Unit tests for extract_text_from_json — the content extraction layer."""

    def test_string_value(self):
        assert extract_text_from_json("hello world") == "hello world"

    def test_number_value(self):
        assert extract_text_from_json(1500) == "1500"

    def test_float_value(self):
        assert extract_text_from_json(3.14) == "3.14"

    def test_boolean_true(self):
        assert extract_text_from_json(True) == "true"

    def test_boolean_false(self):
        assert extract_text_from_json(False) == "false"

    def test_none_value(self):
        assert extract_text_from_json(None) == ""

    def test_flat_object(self):
        result = extract_text_from_json({"name": "Alice", "age": 30})
        assert "name" in result
        assert "Alice" in result
        assert "age" in result
        assert "30" in result

    def test_nested_object(self):
        result = extract_text_from_json(
            {
                "trip": {
                    "destination": "Miami",
                    "budget": 1500,
                }
            }
        )
        assert "trip" in result
        assert "destination" in result
        assert "Miami" in result
        assert "budget" in result
        assert "1500" in result

    def test_array(self):
        result = extract_text_from_json(["alpha", "beta", "gamma"])
        assert "alpha" in result
        assert "beta" in result
        assert "gamma" in result

    def test_array_of_objects(self):
        result = extract_text_from_json(
            [
                {"name": "Alice"},
                {"name": "Bob"},
            ]
        )
        assert "Alice" in result
        assert "Bob" in result

    def test_no_json_structural_chars(self):
        result = extract_text_from_json({"key": "value", "list": [1, 2]})
        assert "{" not in result
        assert "}" not in result
        assert "[" not in result
        assert "]" not in result
        assert ":" not in result
        # Commas may appear in string values, but not as structural delimiters

    def test_empty_object(self):
        assert extract_text_from_json({}) == ""

    def test_empty_array(self):
        assert extract_text_from_json([]) == ""

    def test_deeply_nested(self):
        result = extract_text_from_json({"a": {"b": {"c": {"d": "deep_value"}}}})
        assert "deep_value" in result
        assert "a" in result
        assert "b" in result
        assert "c" in result
        assert "d" in result


class TestSearchIndexing:
    """Tests that store/delete properly sync the FTS index."""

    def test_store_indexes_document(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "travel/miami/plan", {"destination": "Miami Beach", "budget": 2000})
        result = search(ns, "Miami")
        assert result["total_results"] == 1
        assert result["results"][0]["key"] == "travel/miami/plan"

    def test_store_update_reindexes(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/updatable", {"destination": "original_unique_term"})
        store(ns, "test/updatable", {"destination": "replacement_unique_term"})
        # Old content should not match
        result = search(ns, "original_unique_term")
        assert result["total_results"] == 0
        # New content should match
        result = search(ns, "replacement_unique_term")
        assert result["total_results"] == 1

    def test_delete_deindexes(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "travel/miami/plan", {"destination": "Miami Beach"})
        delete_key(ns, "travel/miami/plan")
        result = search(ns, "Miami")
        assert result["total_results"] == 0

    def test_metadata_indexed(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"data": "content"}, metadata={"producer": "windsurf"})
        result = search(ns, "windsurf")
        assert result["total_results"] == 1

    def test_key_indexed(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "research/quantum/sources", {"note": "some data"})
        result = search(ns, "quantum")
        assert result["total_results"] == 1


class TestSearchService:
    """Tests for the search() function itself."""

    def test_basic_search(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/alpha", {"content": "The quick brown fox"})
        store(ns, "test/beta", {"content": "The lazy dog"})
        result = search(ns, "fox")
        assert result["total_results"] == 1
        assert result["results"][0]["key"] == "test/alpha"

    def test_search_returns_snippets(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"content": "The quick brown fox jumps over the lazy dog"})
        result = search(ns, "fox")
        assert result["total_results"] == 1
        assert "snippet" in result["results"][0]
        # Snippet should contain the match but not the full original value
        assert (
            "fox" in result["results"][0]["snippet"].lower()
            or "<mark>" in result["results"][0]["snippet"]
        )

    def test_search_returns_metadata_fields(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"data": "searchable content"})
        result = search(ns, "searchable")
        entry = result["results"][0]
        assert "key" in entry
        assert "snippet" in entry
        assert "score" in entry
        assert "revision" in entry
        assert "size_bytes" in entry
        assert "updated_at" in entry
        # Score should be non-negative (we negate FTS5 rank)
        assert entry["score"] >= 0

    def test_search_does_not_return_full_values(self, test_account):
        """Search must return snippets, never full document values (v2 §6.3)."""
        ns = test_account["namespace_id"]
        long_text = "unique_marker " + ("padding text " * 100)
        store(ns, "test/doc", {"content": long_text})
        result = search(ns, "unique_marker")
        assert result["total_results"] == 1
        entry = result["results"][0]
        # The snippet should be much shorter than the full value
        assert len(entry["snippet"]) < len(long_text)
        # No "value" field in search results
        assert "value" not in entry

    def test_search_empty_query_rejected(self, test_account):
        ns = test_account["namespace_id"]
        with pytest.raises(MemoryOperationError) as exc_info:
            search(ns, "")
        assert exc_info.value.error_code == "invalid_request"

    def test_search_whitespace_query_rejected(self, test_account):
        ns = test_account["namespace_id"]
        with pytest.raises(MemoryOperationError) as exc_info:
            search(ns, "   ")
        assert exc_info.value.error_code == "invalid_request"

    def test_search_no_results(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"content": "hello world"})
        result = search(ns, "nonexistent_term_xyz")
        assert result["total_results"] == 0
        assert result["results"] == []

    def test_search_hyphenated_terms(self, test_account):
        """Hyphenated queries should not cause FTS5 syntax errors."""
        ns = test_account["namespace_id"]
        store(ns, "testing/s4-multi/doc", {"content": "s4-multi agent-a results"})
        result = search(ns, "s4-multi")
        assert result["total_results"] == 1

    def test_search_special_characters_safe(self, test_account):
        """Queries with FTS5 operators should be treated as literals."""
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"content": "agent-a AND agent-b OR agent-c"})
        # These would be FTS5 operators if not sanitized
        result = search(ns, "agent-a")
        assert result["total_results"] == 1

    def test_search_quoted_terms(self, test_account):
        """Queries containing double quotes should not break FTS5."""
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"content": 'He said "hello world" to everyone'})
        result = search(ns, '"hello"')
        assert result["total_results"] == 1

    def test_search_respects_limit(self, test_account):
        ns = test_account["namespace_id"]
        for i in range(10):
            store(ns, f"test/doc-{i:03d}", {"content": f"searchable item {i}"})
        result = search(ns, "searchable", limit=3)
        assert len(result["results"]) <= 3

    def test_search_multiple_matches_ranked(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/alpha", {"content": "quantum quantum quantum computing"})
        store(ns, "test/beta", {"content": "quantum physics"})
        result = search(ns, "quantum")
        assert result["total_results"] == 2
        # Higher score should come first (more occurrences)
        assert result["results"][0]["score"] >= result["results"][1]["score"]


class TestSearchNamespaceIsolation:
    """Critical: search must never return results from other namespaces."""

    def test_search_isolated_between_namespaces(self, test_account):
        from human_memory.services.account_service import create_account

        ns_a = test_account["namespace_id"]
        account_b = create_account("other@example.com")
        ns_b = account_b["namespace_id"]

        store(ns_a, "test/secret", {"content": "classified information alpha"})
        store(ns_b, "test/public", {"content": "public information beta"})

        result_a = search(ns_a, "classified")
        assert result_a["total_results"] == 1
        assert result_a["results"][0]["key"] == "test/secret"

        result_b = search(ns_b, "classified")
        assert result_b["total_results"] == 0

        result_b2 = search(ns_b, "public")
        assert result_b2["total_results"] == 1


class TestFTS5AdversarialInputs:
    """Adversarial inputs must not cause 500s or FTS5 syntax errors."""

    def test_null_bytes_in_query(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"content": "normal text"})
        result = search(ns, "normal\x00injected")
        # Must not raise — result may be 0 or 1 depending on tokenization
        assert result["total_results"] >= 0

    def test_fts5_near_operator(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"content": "hello world"})
        result = search(ns, "NEAR(hello, world)")
        assert result["total_results"] >= 0

    def test_fts5_not_operator(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"content": "positive result"})
        result = search(ns, "NOT positive")
        assert result["total_results"] >= 0

    def test_fts5_or_operator(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"content": "alpha beta"})
        result = search(ns, "alpha OR beta")
        assert result["total_results"] >= 0

    def test_fts5_and_operator(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"content": "alpha beta"})
        result = search(ns, "alpha AND beta")
        assert result["total_results"] >= 0

    def test_fts5_column_filter_syntax(self, test_account):
        """Column filter syntax (e.g. 'key:value') must not leak cross-column."""
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"content": "safe data"})
        result = search(ns, "key:test")
        assert result["total_results"] >= 0

    def test_nested_double_quotes(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"content": 'He said "hello" and "goodbye"'})
        result = search(ns, '"hello" "goodbye"')
        assert result["total_results"] >= 0

    def test_unbalanced_quotes(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"content": "some content"})
        result = search(ns, '"unbalanced')
        assert result["total_results"] >= 0

    def test_asterisk_wildcard(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"content": "testing wildcards"})
        result = search(ns, "test*")
        assert result["total_results"] >= 0

    def test_caret_prefix_query(self, test_account):
        """FTS5 ^ prefix operator must be neutralized."""
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"content": "initial token"})
        result = search(ns, "^initial")
        assert result["total_results"] >= 0

    def test_unicode_cjk(self, test_account):
        ns = test_account["namespace_id"]
        store(
            ns,
            "test/doc",
            {
                "content": "Chinese: \u4f60\u597d\u4e16\u754c Japanese: \u3053\u3093\u306b\u3061\u306f"
            },
        )
        result = search(ns, "\u4f60\u597d")
        assert result["total_results"] >= 0

    def test_unicode_emoji(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"content": "rocket launch \U0001f680\U0001f680\U0001f680"})
        result = search(ns, "\U0001f680")
        assert result["total_results"] >= 0

    def test_unicode_rtl(self, test_account):
        ns = test_account["namespace_id"]
        store(
            ns,
            "test/doc",
            {
                "content": "\u0645\u0631\u062d\u0628\u0627 \u0628\u0627\u0644\u0639\u0627\u0644\u0645"
            },
        )
        result = search(ns, "\u0645\u0631\u062d\u0628\u0627")
        assert result["total_results"] >= 0

    def test_very_long_query(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"content": "findme"})
        long_query = "findme " + "padding " * 500
        result = search(ns, long_query)
        assert result["total_results"] >= 0

    def test_only_special_characters(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"content": "normal"})
        result = search(ns, "!@#$%^&*()")
        assert result["total_results"] >= 0

    def test_sql_injection_attempt(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"content": "safe"})
        result = search(ns, "'; DROP TABLE memory_fts; --")
        assert result["total_results"] >= 0

    def test_fts5_curly_brace_column_filter(self, test_account):
        """FTS5 {col1 col2}: syntax must be neutralized."""
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"content": "targeted"})
        result = search(ns, "{value_text}: targeted")
        assert result["total_results"] >= 0

    def test_backslash_sequences(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"content": "backslash test"})
        result = search(ns, "backslash\\test")
        assert result["total_results"] >= 0

    def test_plus_minus_operators(self, test_account):
        """FTS5 + prefix should be neutralized."""
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"content": "positive negative"})
        result = search(ns, "+positive -negative")
        assert result["total_results"] >= 0


class TestSearchAuditLogging:
    """Search operations must be audit-logged (v2 §8.8)."""

    def test_search_creates_audit_entry(self, test_account):
        from human_memory.services import audit_service

        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"content": "auditable search target"})
        search(ns, "auditable", token_jti="pat_test123")

        log = audit_service.get_audit_log(ns, limit=10)
        search_entries = [e for e in log["entries"] if e["operation"] == "search"]
        assert len(search_entries) >= 1
        entry = search_entries[0]
        assert entry["key"] == "auditable"  # query text logged
        assert entry["token_jti"] == "pat_test123"
