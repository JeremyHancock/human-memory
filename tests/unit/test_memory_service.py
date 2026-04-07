"""Tests for core memory operations: store, retrieve, list, delete."""

import pytest

from human_memory.services.memory_service import (
    MemoryOperationError,
    store,
    retrieve,
    retrieve_batch,
    list_keys,
    delete_key,
    delete_by_prefix,
)


class TestStore:
    def test_store_new_document(self, test_account):
        ns = test_account["namespace_id"]
        result = store(ns, "test/doc", {"hello": "world"})
        assert result["status"] == "stored"
        assert result["key"] == "test/doc"
        assert result["revision"] == 1
        assert result["size_bytes"] > 0

    def test_store_updates_existing(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"v": 1})
        result = store(ns, "test/doc", {"v": 2})
        assert result["revision"] == 2

    def test_store_with_metadata(self, test_account):
        ns = test_account["namespace_id"]
        result = store(ns, "test/doc", {"v": 1}, metadata={"producer": "test"})
        assert result["status"] == "stored"

        doc = retrieve(ns, "test/doc")
        assert doc["metadata"] == {"producer": "test"}

    def test_store_returns_content_hash(self, test_account):
        """Store response includes SHA-256 hash of canonical JSON."""
        import hashlib

        ns = test_account["namespace_id"]
        result = store(ns, "test/hash", {"b": 2, "a": 1})
        assert "content_sha256" in result
        # Canonical JSON: keys sorted, compact separators
        expected = hashlib.sha256(b'{"a":1,"b":2}').hexdigest()
        assert result["content_sha256"] == expected

    def test_store_canonicalizes_json(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"b": 2, "a": 1})
        doc = retrieve(ns, "test/doc")
        # Value should be deserialized from canonical form
        assert list(doc["value"].keys()) == ["a", "b"]

    def test_store_rejects_nan(self, test_account):
        ns = test_account["namespace_id"]
        with pytest.raises(MemoryOperationError) as exc_info:
            store(ns, "test/doc", float("nan"))
        assert exc_info.value.error_code == "invalid_json"

    def test_store_invalid_key(self, test_account):
        ns = test_account["namespace_id"]
        with pytest.raises(MemoryOperationError) as exc_info:
            store(ns, "INVALID KEY!", {"v": 1})
        assert exc_info.value.error_code == "invalid_key"

    def test_store_bad_metadata(self, test_account):
        ns = test_account["namespace_id"]
        with pytest.raises(MemoryOperationError):
            store(ns, "test/doc", {"v": 1}, metadata={"nested": {"a": 1}})


class TestOptimisticConcurrency:
    def test_if_revision_match(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"v": 1})
        result = store(ns, "test/doc", {"v": 2}, if_revision=1)
        assert result["revision"] == 2

    def test_if_revision_mismatch(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"v": 1})
        with pytest.raises(MemoryOperationError) as exc_info:
            store(ns, "test/doc", {"v": 2}, if_revision=99)
        assert exc_info.value.error_code == "revision_mismatch"
        assert exc_info.value.extra["expected"] == 99
        assert exc_info.value.extra["actual"] == 1

    def test_if_revision_on_new_doc_fails(self, test_account):
        ns = test_account["namespace_id"]
        with pytest.raises(MemoryOperationError) as exc_info:
            store(ns, "test/new", {"v": 1}, if_revision=1)
        assert exc_info.value.error_code == "revision_mismatch"


class TestRetrieve:
    def test_retrieve_found(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"msg": "hello"})
        result = retrieve(ns, "test/doc")
        assert result["found"] is True
        assert result["value"] == {"msg": "hello"}
        assert result["revision"] == 1
        assert result["key"] == "test/doc"

    def test_retrieve_not_found(self, test_account):
        ns = test_account["namespace_id"]
        result = retrieve(ns, "test/missing")
        assert result["found"] is False
        assert result["key"] == "test/missing"

    def test_retrieve_never_404(self, test_account):
        """Design spec: retrieve always returns 200 with found: true/false."""
        ns = test_account["namespace_id"]
        result = retrieve(ns, "test/missing")
        assert "found" in result
        assert result["found"] is False

    def test_retrieve_invalid_key(self, test_account):
        ns = test_account["namespace_id"]
        with pytest.raises(MemoryOperationError) as exc_info:
            retrieve(ns, "BAD!")
        assert exc_info.value.error_code == "invalid_key"


class TestListKeys:
    def test_list_empty(self, test_account):
        ns = test_account["namespace_id"]
        result = list_keys(ns)
        assert result["keys"] == []
        assert result["total_count"] == 0

    def test_list_returns_metadata_not_values(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"secret": "data"}, metadata={"producer": "test"})
        result = list_keys(ns)
        assert len(result["keys"]) == 1
        entry = result["keys"][0]
        assert "value" not in entry
        assert entry["key"] == "test/doc"
        assert entry["revision"] == 1
        assert entry["size_bytes"] > 0
        assert entry["metadata"] == {"producer": "test"}

    def test_list_prefix_filter(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "travel/plan", {"v": 1})
        store(ns, "travel/budget", {"v": 2})
        store(ns, "work/tasks", {"v": 3})

        result = list_keys(ns, prefix="travel/")
        assert result["total_count"] == 2
        keys = [k["key"] for k in result["keys"]]
        assert "travel/plan" in keys
        assert "travel/budget" in keys
        assert "work/tasks" not in keys

    def test_list_pagination(self, test_account):
        ns = test_account["namespace_id"]
        for i in range(5):
            store(ns, f"test/doc-{i:03d}", {"i": i})

        # Get first page
        result = list_keys(ns, limit=2)
        assert len(result["keys"]) == 2
        assert result["next_cursor"] is not None
        assert result["total_count"] == 5

        # Get next page
        result2 = list_keys(ns, limit=2, cursor=result["next_cursor"])
        assert len(result2["keys"]) == 2

        # Keys should not overlap
        page1_keys = {k["key"] for k in result["keys"]}
        page2_keys = {k["key"] for k in result2["keys"]}
        assert page1_keys.isdisjoint(page2_keys)

    def test_list_sorted_by_key(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "zzz/last", {"v": 1})
        store(ns, "aaa/first", {"v": 2})
        store(ns, "mmm/middle", {"v": 3})

        result = list_keys(ns)
        keys = [k["key"] for k in result["keys"]]
        assert keys == sorted(keys)


class TestDeleteKey:
    def test_delete_existing(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"v": 1})
        assert delete_key(ns, "test/doc") is True

        result = retrieve(ns, "test/doc")
        assert result["found"] is False

    def test_delete_nonexistent(self, test_account):
        ns = test_account["namespace_id"]
        assert delete_key(ns, "test/missing") is False

    def test_delete_updates_namespace_stats(self, test_account):
        ns = test_account["namespace_id"]
        from human_memory.services.namespace_service import get_namespace_status

        store(ns, "test/doc", {"v": 1})
        status_before = get_namespace_status(ns)
        assert status_before["document_count"] == 1

        delete_key(ns, "test/doc")
        status_after = get_namespace_status(ns)
        assert status_after["document_count"] == 0
        assert status_after["total_bytes"] == 0


class TestNamespaceIsolation:
    def test_different_namespaces_isolated(self):
        """Critical invariant: namespace isolation at storage layer."""
        from human_memory.services.account_service import create_account

        acct1 = create_account("user1@example.com")
        acct2 = create_account("user2@example.com")

        store(acct1["namespace_id"], "test/doc", {"owner": "user1"})
        store(acct2["namespace_id"], "test/doc", {"owner": "user2"})

        doc1 = retrieve(acct1["namespace_id"], "test/doc")
        doc2 = retrieve(acct2["namespace_id"], "test/doc")

        assert doc1["value"]["owner"] == "user1"
        assert doc2["value"]["owner"] == "user2"

    def test_list_only_own_namespace(self):
        from human_memory.services.account_service import create_account

        acct1 = create_account("user1@example.com")
        acct2 = create_account("user2@example.com")

        store(acct1["namespace_id"], "test/doc", {"v": 1})

        result = list_keys(acct2["namespace_id"])
        assert result["total_count"] == 0


class TestPrefixScoping:
    """Test prefix enforcement on store and retrieve."""

    def test_store_allowed_prefix(self, test_account):
        result = store(
            test_account["namespace_id"],
            "travel/plan",
            {"x": 1},
            allowed_prefixes=["travel/"],
        )
        assert result["status"] == "stored"

    def test_store_disallowed_prefix(self, test_account):
        with pytest.raises(MemoryOperationError) as exc_info:
            store(
                test_account["namespace_id"],
                "secret/plan",
                {"x": 1},
                allowed_prefixes=["travel/"],
            )
        assert exc_info.value.error_code == "prefix_not_allowed"
        assert exc_info.value.status_code == 403

    def test_retrieve_allowed_prefix(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "travel/plan", {"x": 1})
        result = retrieve(ns, "travel/plan", allowed_prefixes=["travel/"])
        assert result["found"] is True

    def test_retrieve_disallowed_prefix(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "secret/plan", {"x": 1})
        with pytest.raises(MemoryOperationError) as exc_info:
            retrieve(ns, "secret/plan", allowed_prefixes=["travel/"])
        assert exc_info.value.error_code == "prefix_not_allowed"

    def test_no_prefixes_allows_all(self, test_account):
        ns = test_account["namespace_id"]
        result = store(ns, "anything/here", {"x": 1}, allowed_prefixes=None)
        assert result["status"] == "stored"

    def test_multiple_prefixes(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "travel/plan", {"x": 1}, allowed_prefixes=["travel/", "work/"])
        store(ns, "work/tasks", {"x": 2}, allowed_prefixes=["travel/", "work/"])
        with pytest.raises(MemoryOperationError):
            store(ns, "secret/plan", {"x": 3}, allowed_prefixes=["travel/", "work/"])


class TestListPrefixFiltering:
    """Test silent prefix filtering on list."""

    def test_list_filtered_by_token_prefixes(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "travel/plan", {"x": 1})
        store(ns, "work/tasks", {"x": 2})
        store(ns, "secret/plan", {"x": 3})

        result = list_keys(ns, allowed_prefixes=["travel/"])
        assert result["total_count"] == 1
        assert result["keys"][0]["key"] == "travel/plan"

    def test_list_total_count_reflects_filtering(self, test_account):
        ns = test_account["namespace_id"]
        for i in range(5):
            store(ns, f"travel/doc{i}", {"i": i})
        store(ns, "work/tasks", {"x": 1})

        result = list_keys(ns, allowed_prefixes=["travel/"])
        assert result["total_count"] == 5

    def test_list_caller_prefix_intersects_token_prefix(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "travel/plan", {"x": 1})
        store(ns, "work/tasks", {"x": 2})

        # Caller asks for travel/ which is within token's allowed prefixes
        result = list_keys(ns, prefix="travel/", allowed_prefixes=["travel/", "work/"])
        assert result["total_count"] == 1
        assert result["keys"][0]["key"] == "travel/plan"

    def test_list_caller_prefix_outside_token_prefix(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "secret/plan", {"x": 1})

        # Caller asks for secret/ but token only allows travel/
        result = list_keys(ns, prefix="secret/", allowed_prefixes=["travel/"])
        assert result["total_count"] == 0
        assert result["keys"] == []

    def test_list_no_prefixes_returns_all(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "travel/plan", {"x": 1})
        store(ns, "work/tasks", {"x": 2})

        result = list_keys(ns, allowed_prefixes=None)
        assert result["total_count"] == 2


class TestBulkDelete:
    """Tests for delete_by_prefix() — bulk delete by key prefix."""

    def test_delete_by_prefix_deletes_matching(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "travel/tokyo/flights", {"airline": "JAL"})
        store(ns, "travel/tokyo/food", {"ramen": True})
        store(ns, "travel/tokyo/budget", {"total": 3000})
        store(ns, "work/project-a/notes", {"status": "active"})

        count = delete_by_prefix(ns, "travel/tokyo/")
        assert count == 3

        # Work doc should remain
        result = retrieve(ns, "work/project-a/notes")
        assert result["found"] is True

        # Tokyo docs should be gone
        result = retrieve(ns, "travel/tokyo/flights")
        assert result["found"] is False

    def test_delete_by_prefix_deindexes_fts(self, test_account):
        from human_memory.services.memory_service import search

        ns = test_account["namespace_id"]
        store(ns, "travel/tokyo/food", {"cuisine": "incredible sushi restaurants"})
        delete_by_prefix(ns, "travel/tokyo/")

        result = search(ns, "sushi")
        assert result["total_results"] == 0

    def test_delete_by_prefix_updates_stats(self, test_account):
        from human_memory.services import namespace_service

        ns = test_account["namespace_id"]
        store(ns, "test/bulk-a/doc1", {"data": "a"})
        store(ns, "test/bulk-a/doc2", {"data": "b"})
        store(ns, "test/bulk-b/doc1", {"data": "c"})

        before = namespace_service.get_namespace_usage(ns)
        delete_by_prefix(ns, "test/bulk-a/")
        after = namespace_service.get_namespace_usage(ns)

        assert after["document_count"] == before["document_count"] - 2

    def test_delete_by_prefix_audit_logged(self, test_account):
        from human_memory.services import audit_service

        ns = test_account["namespace_id"]
        store(ns, "test/audit/doc1", {"v": 1})
        store(ns, "test/audit/doc2", {"v": 2})
        delete_by_prefix(ns, "test/audit/")

        log = audit_service.get_audit_log(ns, limit=10)
        bulk_entries = [e for e in log["entries"] if e["operation"] == "bulk_delete"]
        assert len(bulk_entries) >= 1
        assert bulk_entries[0]["key"] == "test/audit/"

    def test_delete_by_prefix_frozen_namespace(self, test_account):
        from human_memory.services import namespace_service

        ns = test_account["namespace_id"]
        store(ns, "test/freeze/doc", {"v": 1})
        namespace_service.set_namespace_writable(ns, writable=False)
        try:
            with pytest.raises(MemoryOperationError) as exc_info:
                delete_by_prefix(ns, "test/freeze/")
            assert exc_info.value.error_code == "namespace_frozen"
        finally:
            namespace_service.set_namespace_writable(ns, writable=True)

    def test_delete_by_prefix_no_matches(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/keep/doc", {"v": 1})
        count = delete_by_prefix(ns, "nonexistent/prefix/")
        assert count == 0

        # Original doc unaffected
        result = retrieve(ns, "test/keep/doc")
        assert result["found"] is True

    def test_delete_all(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "alpha/doc", {"v": 1})
        store(ns, "beta/doc", {"v": 2})
        store(ns, "gamma/doc", {"v": 3})

        count = delete_by_prefix(ns, prefix=None)
        assert count == 3

        result = list_keys(ns)
        assert result["total_count"] == 0


class TestProvenance:
    """Tests for created_by_jti and last_modified_by_jti tracking (3.1)."""

    def test_store_sets_created_by_jti(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "prov/doc", {"v": 1}, token_jti="pat_creator")
        doc = retrieve(ns, "prov/doc")
        assert doc["created_by_jti"] == "pat_creator"
        assert doc["last_modified_by_jti"] == "pat_creator"

    def test_update_preserves_created_by_jti(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "prov/doc", {"v": 1}, token_jti="pat_creator")
        store(ns, "prov/doc", {"v": 2}, token_jti="pat_updater")
        doc = retrieve(ns, "prov/doc")
        assert doc["created_by_jti"] == "pat_creator"
        assert doc["last_modified_by_jti"] == "pat_updater"

    def test_multiple_updates_track_last_modifier(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "prov/doc", {"v": 1}, token_jti="pat_a")
        store(ns, "prov/doc", {"v": 2}, token_jti="pat_b")
        store(ns, "prov/doc", {"v": 3}, token_jti="pat_c")
        doc = retrieve(ns, "prov/doc")
        assert doc["created_by_jti"] == "pat_a"
        assert doc["last_modified_by_jti"] == "pat_c"

    def test_store_without_jti_sets_null(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "prov/nojti", {"v": 1})
        doc = retrieve(ns, "prov/nojti")
        assert doc["created_by_jti"] is None
        assert doc["last_modified_by_jti"] is None

    def test_list_includes_provenance(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "prov/list-a", {"v": 1}, token_jti="pat_x")
        store(ns, "prov/list-b", {"v": 2}, token_jti="pat_y")
        result = list_keys(ns, prefix="prov/list")
        assert len(result["keys"]) == 2
        for entry in result["keys"]:
            assert "created_by_jti" in entry
            assert "last_modified_by_jti" in entry
        jtis = {e["key"]: e["created_by_jti"] for e in result["keys"]}
        assert jtis["prov/list-a"] == "pat_x"
        assert jtis["prov/list-b"] == "pat_y"

    def test_retrieve_not_found_has_no_provenance(self, test_account):
        ns = test_account["namespace_id"]
        doc = retrieve(ns, "prov/missing")
        assert doc["found"] is False
        assert "created_by_jti" not in doc


class TestRetrieveBatch:
    """Tests for retrieve_batch() — batch retrieval of multiple keys."""

    def test_all_found(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/aaa", {"v": 1})
        store(ns, "test/bbb", {"v": 2})
        store(ns, "test/ccc", {"v": 3})

        result = retrieve_batch(ns, ["test/aaa", "test/bbb", "test/ccc"], max_keys=50)
        assert len(result["results"]) == 3
        assert all(r["found"] is True for r in result["results"])

    def test_mixed_found_not_found(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/exists", {"v": 1})

        result = retrieve_batch(ns, ["test/exists", "test/missing"], max_keys=50)
        assert len(result["results"]) == 2
        assert result["results"][0]["found"] is True
        assert result["results"][0]["value"] == {"v": 1}
        assert result["results"][1]["found"] is False
        assert result["results"][1]["key"] == "test/missing"

    def test_preserves_request_order(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/zzz", {"v": 3})
        store(ns, "test/aaa", {"v": 1})
        store(ns, "test/mmm", {"v": 2})

        result = retrieve_batch(ns, ["test/zzz", "test/aaa", "test/mmm"], max_keys=50)
        keys = [r["key"] for r in result["results"]]
        assert keys == ["test/zzz", "test/aaa", "test/mmm"]

    def test_deduplicates_keys(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/doc", {"v": 1})

        result = retrieve_batch(ns, ["test/doc", "test/doc", "test/doc"], max_keys=50)
        assert len(result["results"]) == 1
        assert result["results"][0]["key"] == "test/doc"

    def test_invalid_key_rejects_whole_batch(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "test/good", {"v": 1})

        with pytest.raises(MemoryOperationError) as exc_info:
            retrieve_batch(ns, ["test/good", "BAD KEY!"], max_keys=50)
        assert exc_info.value.error_code == "invalid_key"

    def test_prefix_violation_rejects_whole_batch(self, test_account):
        ns = test_account["namespace_id"]
        store(ns, "travel/plan", {"v": 1})
        store(ns, "secret/plan", {"v": 2})

        with pytest.raises(MemoryOperationError) as exc_info:
            retrieve_batch(
                ns,
                ["travel/plan", "secret/plan"],
                max_keys=50,
                allowed_prefixes=["travel/"],
            )
        assert exc_info.value.error_code == "prefix_not_allowed"

    def test_exceeds_max_keys(self, test_account):
        ns = test_account["namespace_id"]
        keys = [f"test/doc-{i:03d}" for i in range(10)]

        with pytest.raises(MemoryOperationError) as exc_info:
            retrieve_batch(ns, keys, max_keys=5)
        assert exc_info.value.status_code == 422

    def test_empty_keys_list(self, test_account):
        ns = test_account["namespace_id"]
        with pytest.raises(MemoryOperationError) as exc_info:
            retrieve_batch(ns, [], max_keys=50)
        assert exc_info.value.status_code == 422

    def test_audit_logged_per_key(self, test_account):
        from human_memory.services import audit_service

        ns = test_account["namespace_id"]
        store(ns, "test/logged-a", {"v": 1})

        retrieve_batch(ns, ["test/logged-a", "test/logged-b"], max_keys=50)

        log = audit_service.get_audit_log(ns, limit=20)
        retrieve_entries = [
            e
            for e in log["entries"]
            if e["operation"] == "retrieve" and e["key"] in ("test/logged-a", "test/logged-b")
        ]
        assert len(retrieve_entries) >= 2
        results = {e["key"]: e["result"] for e in retrieve_entries}
        assert results["test/logged-a"] == "success"
        assert results["test/logged-b"] == "not_found"


class TestStoreAtomicity:
    """Verify store() writes memory entry, namespace stats, and audit atomically."""

    def test_store_creates_audit_entry(self, test_account):
        """Store should produce an audit log entry in the same transaction."""
        from human_memory.services import audit_service

        ns = test_account["namespace_id"]
        store(ns, "atom/doc", {"v": 1})

        audit = audit_service.get_audit_log(ns, limit=10)
        store_entries = [e for e in audit["entries"] if e["operation"] == "store"]
        assert len(store_entries) >= 1
        assert store_entries[0]["key"] == "atom/doc"
        assert store_entries[0]["seq"] is not None

    def test_store_updates_namespace_stats(self, test_account):
        """Store should update namespace stats in the same transaction."""
        from human_memory.services import namespace_service

        ns = test_account["namespace_id"]
        store(ns, "atom/stats", {"data": "test"})

        status = namespace_service.get_namespace_status(ns)
        assert status["document_count"] >= 1
        assert status["total_bytes"] > 0

    def test_store_atomicity_on_audit_failure(self, test_account, monkeypatch):
        """If audit logging fails, the entire store should roll back."""
        from human_memory.services import audit_service, namespace_service

        ns = test_account["namespace_id"]

        # Get baseline stats
        status_before = namespace_service.get_namespace_status(ns)
        count_before = status_before["document_count"] if status_before else 0

        # Make audit logging raise an error
        original_log = audit_service.log_operation

        def failing_log(*args, **kwargs):
            if kwargs.get("conn") is not None:
                # Only fail when called with shared connection (inside store's transaction)
                raise RuntimeError("Simulated audit failure")
            return original_log(*args, **kwargs)

        monkeypatch.setattr(audit_service, "log_operation", failing_log)

        with pytest.raises(RuntimeError, match="Simulated audit failure"):
            store(ns, "atom/should-not-exist", {"v": 1})

        # Memory entry should NOT exist (rolled back)
        result = retrieve(ns, "atom/should-not-exist")
        assert result["found"] is False

        # Namespace stats should be unchanged (rolled back)
        status_after = namespace_service.get_namespace_status(ns)
        count_after = status_after["document_count"] if status_after else 0
        assert count_after == count_before
