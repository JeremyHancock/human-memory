"""Tests for the briefing endpoint: counts, prefixes, recency, empty namespace, audit."""

from human_memory.services.memory_service import (
    briefing,
    get_top_prefixes,
    get_recent_keys,
    get_last_activity,
    store,
)


class TestTopPrefixes:
    """Unit tests for the shared get_top_prefixes helper."""

    def test_no_documents(self, test_account):
        ns = test_account["namespace_id"]
        result = get_top_prefixes(ns)
        assert result == []

    def test_single_prefix(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "travel/miami/plan", {"v": 1})
        store(ns, "travel/paris/plan", {"v": 2})
        result = get_top_prefixes(ns)
        assert len(result) == 1
        assert result[0]["prefix"] == "travel/"
        assert result[0]["count"] == 2

    def test_multiple_prefixes_sorted_by_count(self, test_account):
        ns = test_account["namespace_id"]
        for i in range(5):
            store(ns, f"work/doc-{i:03d}", {"v": i})
        for i in range(3):
            store(ns, f"personal/doc-{i:03d}", {"v": i})
        store(ns, "misc/single", {"v": 1})

        result = get_top_prefixes(ns)
        assert len(result) == 3
        assert result[0]["prefix"] == "work/"
        assert result[0]["count"] == 5
        assert result[1]["prefix"] == "personal/"
        assert result[1]["count"] == 3
        assert result[2]["prefix"] == "misc/"
        assert result[2]["count"] == 1

    def test_max_prefixes_limit(self, test_account):
        ns = test_account["namespace_id"]
        for i in range(5):
            store(ns, f"prefix{i}/doc", {"v": i})
        result = get_top_prefixes(ns, max_prefixes=3)
        assert len(result) == 3


class TestRecentKeys:
    def test_no_documents(self, test_account):
        ns = test_account["namespace_id"]
        result = get_recent_keys(ns)
        assert result == []

    def test_returns_most_recent_first(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/alpha", {"v": 1})
        store(ns, "test/beta", {"v": 2})
        store(ns, "test/gamma", {"v": 3})
        result = get_recent_keys(ns, limit=10)
        assert len(result) == 3
        # Most recent should be first
        assert result[0]["key"] == "test/gamma"

    def test_respects_limit(self, test_account):
        ns = test_account["namespace_id"]
        for i in range(10):
            store(ns, f"test/doc-{i:03d}", {"v": i})
        result = get_recent_keys(ns, limit=3)
        assert len(result) == 3

    def test_includes_required_fields(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"v": 1})
        result = get_recent_keys(ns)
        entry = result[0]
        assert "key" in entry
        assert "revision" in entry
        assert "size_bytes" in entry
        assert "updated_at" in entry


class TestLastActivity:
    def test_no_documents(self, test_account):
        ns = test_account["namespace_id"]
        result = get_last_activity(ns)
        assert result is None

    def test_returns_timestamp(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"v": 1})
        result = get_last_activity(ns)
        assert result is not None
        assert "T" in result  # ISO format


class TestBriefingService:
    """Tests for the briefing() function itself."""

    def test_empty_namespace(self, test_account):
        ns = test_account["namespace_id"]
        result = briefing(ns)
        assert result["total_documents"] == 0
        assert result["total_bytes"] == 0
        assert result["last_activity"] is None
        assert result["top_prefixes"] == []
        assert result["recent_keys"] == []
        assert result["quota"]["used_bytes"] == 0
        assert result["quota"]["max_bytes"] > 0
        assert result["quota"]["used_documents"] == 0
        assert result["quota"]["max_documents"] > 0

    def test_populated_namespace(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "travel/miami/plan", {"destination": "Miami"})
        store(ns, "travel/paris/plan", {"destination": "Paris"})
        store(ns, "work/project-a/notes", {"content": "notes"})

        result = briefing(ns)
        assert result["total_documents"] == 3
        assert result["total_bytes"] > 0
        assert result["last_activity"] is not None
        assert len(result["top_prefixes"]) == 2
        assert len(result["recent_keys"]) == 3
        assert result["quota"]["used_documents"] == 3

    def test_recent_keys_limited_to_10(self, test_account):
        ns = test_account["namespace_id"]
        for i in range(15):
            store(ns, f"test/doc-{i:03d}", {"v": i})
        result = briefing(ns)
        assert len(result["recent_keys"]) == 10

    def test_top_prefixes_limited_to_20(self, test_account):
        ns = test_account["namespace_id"]
        for i in range(25):
            store(ns, f"prefix{i:03d}/doc", {"v": i})
        result = briefing(ns)
        assert len(result["top_prefixes"]) <= 20


class TestBriefingAuditLogging:
    def test_briefing_creates_audit_entry(self, test_account):
        from human_memory.services import audit_service

        ns = test_account["namespace_id"]
        briefing(ns, token_jti="pat_brief123")

        log = audit_service.get_audit_log(ns, limit=10)
        briefing_entries = [e for e in log["entries"] if e["operation"] == "briefing"]
        assert len(briefing_entries) >= 1
        assert briefing_entries[0]["token_jti"] == "pat_brief123"
