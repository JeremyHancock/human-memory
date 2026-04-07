"""Integration tests for the HTTP API endpoints."""


class TestHealthEndpoint:
    def test_health(self, client):
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"


class TestBootstrapEndpoint:
    def test_bootstrap(self, client):
        r = client.get("/bootstrap")
        assert r.status_code == 200
        body = r.json()
        assert "prompt" in body
        assert "endpoints" in body
        assert isinstance(body["endpoints"], list)
        assert len(body["endpoints"]) == 6
        paths = [e["path"] for e in body["endpoints"]]
        assert any("/memory/store" in p for p in paths)


class TestMemoryStoreAPI:
    def test_store_success(self, authed_client):
        client, _ = authed_client
        r = client.post(
            "/memory/store",
            json={
                "key": "test/hello",
                "value": {"msg": "world"},
            },
        )
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "stored"
        assert data["revision"] == 1
        assert "X-RateLimit-Limit" in r.headers
        assert "X-RateLimit-Remaining" in r.headers
        assert int(r.headers["X-RateLimit-Limit"]) > 0
        assert int(r.headers["X-RateLimit-Remaining"]) >= 0

    def test_store_with_metadata(self, authed_client):
        client, _ = authed_client
        r = client.post(
            "/memory/store",
            json={
                "key": "test/meta",
                "value": {"v": 1},
                "metadata": {"producer": "test"},
            },
        )
        assert r.status_code == 200

    def test_store_invalid_key(self, authed_client):
        client, _ = authed_client
        r = client.post(
            "/memory/store",
            json={
                "key": "INVALID!",
                "value": {"v": 1},
            },
        )
        assert r.status_code == 422

    def test_store_no_auth(self, client):
        r = client.post(
            "/memory/store",
            json={
                "key": "test/noauth",
                "value": {"v": 1},
            },
        )
        assert r.status_code == 401

    def test_store_revision_conflict(self, authed_client):
        client, _ = authed_client
        client.post("/memory/store", json={"key": "test/rev", "value": {"v": 1}})
        r = client.post(
            "/memory/store",
            json={
                "key": "test/rev",
                "value": {"v": 2},
                "if_revision": 99,
            },
        )
        assert r.status_code == 409
        assert r.json()["error"] == "revision_mismatch"


class TestMemoryRetrieveAPI:
    def test_retrieve_found(self, authed_client):
        client, _ = authed_client
        client.post("/memory/store", json={"key": "test/doc", "value": {"v": 1}})

        r = client.post("/memory/retrieve", json={"key": "test/doc"})
        assert r.status_code == 200
        data = r.json()
        assert data["found"] is True
        assert data["value"] == {"v": 1}

    def test_retrieve_not_found(self, authed_client):
        client, _ = authed_client
        r = client.post("/memory/retrieve", json={"key": "test/missing"})
        assert r.status_code == 200
        assert r.json()["found"] is False

    def test_retrieve_no_auth(self, client):
        r = client.post("/memory/retrieve", json={"key": "test/doc"})
        assert r.status_code == 401


class TestMemoryRetrieveBatchAPI:
    def test_batch_happy_path(self, authed_client):
        """Batch of 3 keys: 2 found, 1 not."""
        client, _ = authed_client
        client.post("/memory/store", json={"key": "test/aaa", "value": {"v": 1}})
        client.post("/memory/store", json={"key": "test/bbb", "value": {"v": 2}})

        r = client.post(
            "/memory/retrieve-batch",
            json={"keys": ["test/aaa", "test/bbb", "test/missing"]},
        )
        assert r.status_code == 200
        results = r.json()["results"]
        assert len(results) == 3
        assert results[0]["found"] is True
        assert results[0]["value"] == {"v": 1}
        assert results[1]["found"] is True
        assert results[1]["value"] == {"v": 2}
        assert results[2]["found"] is False

    def test_batch_no_auth(self, client):
        r = client.post("/memory/retrieve-batch", json={"keys": ["test/doc"]})
        assert r.status_code == 401

    def test_batch_wrong_scope(self, client, test_account):
        """Token without memory:retrieve scope cannot batch retrieve."""
        from human_memory.services.token_service import create_pat

        token_str, _, _ = create_pat(
            account_id=test_account["id"],
            namespace_id=test_account["namespace_id"],
            scopes=["memory:store"],
            name="write-only",
        )
        client.headers["Authorization"] = f"Bearer {token_str}"
        r = client.post("/memory/retrieve-batch", json={"keys": ["test/doc"]})
        assert r.status_code == 403

    def test_batch_prefix_scoped_violation(self, test_account):
        """Scoped token with batch including out-of-scope key → 403."""
        from human_memory.services.token_service import create_pat
        from human_memory.services.memory_service import store
        from fastapi.testclient import TestClient
        from human_memory.main import app

        ns = test_account["namespace_id"]
        store(ns, "travel/plan", {"v": 1})
        store(ns, "secret/plan", {"v": 2})

        token_str, _, _ = create_pat(
            account_id=test_account["id"],
            namespace_id=ns,
            scopes=["memory:retrieve"],
            name="prefix-scoped",
            expires_in_days=30,
            prefixes=["travel/"],
        )
        c = TestClient(app)
        c.headers["Authorization"] = f"Bearer {token_str}"
        r = c.post("/memory/retrieve-batch", json={"keys": ["travel/plan", "secret/plan"]})
        assert r.status_code == 403
        assert r.json()["error"] == "prefix_not_allowed"

    def test_batch_max_keys_exceeded(self, authed_client, monkeypatch):
        """Exceeding max keys → 422."""
        monkeypatch.setattr("human_memory.config.settings.BATCH_RETRIEVE_MAX_KEYS", 3)
        # Also patch the router's reference
        import human_memory.routers.memory as mem_router

        monkeypatch.setattr(mem_router.settings, "BATCH_RETRIEVE_MAX_KEYS", 3)

        client, _ = authed_client
        r = client.post(
            "/memory/retrieve-batch",
            json={"keys": ["test/a", "test/b", "test/c", "test/d"]},
        )
        assert r.status_code == 422

    def test_batch_rate_limit_decrements_by_batch_size(self, authed_client):
        """Batch of N keys decrements remaining by N."""
        client, _ = authed_client
        r = client.post(
            "/memory/retrieve-batch",
            json={"keys": ["test/a", "test/b", "test/c"]},
        )
        assert r.status_code == 200
        remaining = int(r.headers["X-RateLimit-Remaining"])
        limit = int(r.headers["X-RateLimit-Limit"])
        # 3 keys consumed, so remaining should be limit - 3
        assert remaining == limit - 3

    def test_batch_namespace_isolation(self, client):
        """Keys from another namespace not visible in batch retrieve."""
        from human_memory.services.account_service import create_account
        from human_memory.services.token_service import create_pat
        from human_memory.services.memory_service import store

        acct_a = create_account("batch-alice@example.com")
        acct_b = create_account("batch-bob@example.com")

        store(acct_a["namespace_id"], "shared/key", {"owner": "alice"})

        token_b, _, _ = create_pat(
            account_id=acct_b["id"],
            namespace_id=acct_b["namespace_id"],
            scopes=["memory:retrieve"],
            name="bob-token",
            expires_in_days=30,
        )
        client.headers["Authorization"] = f"Bearer {token_b}"
        r = client.post("/memory/retrieve-batch", json={"keys": ["shared/key"]})
        assert r.status_code == 200
        assert r.json()["results"][0]["found"] is False


class TestMemoryListAPI:
    def test_list_empty(self, authed_client):
        client, _ = authed_client
        r = client.post("/memory/list", json={})
        assert r.status_code == 200
        assert r.json()["keys"] == []
        assert r.json()["total_count"] == 0

    def test_list_with_data(self, authed_client):
        client, _ = authed_client
        client.post("/memory/store", json={"key": "test/aaa", "value": 1})
        client.post("/memory/store", json={"key": "test/bbb", "value": 2})

        r = client.post("/memory/list", json={})
        assert r.status_code == 200
        assert r.json()["total_count"] == 2

    def test_list_prefix_filter(self, authed_client):
        client, _ = authed_client
        client.post("/memory/store", json={"key": "travel/plan", "value": 1})
        client.post("/memory/store", json={"key": "work/tasks", "value": 2})

        r = client.post("/memory/list", json={"prefix": "travel/"})
        assert r.status_code == 200
        assert r.json()["total_count"] == 1
        assert r.json()["keys"][0]["key"] == "travel/plan"

    def test_list_no_auth(self, client):
        r = client.post("/memory/list", json={})
        assert r.status_code == 401


class TestScopeEnforcement:
    def test_store_without_store_scope(self, client, test_account):
        """A token with only retrieve scope cannot store."""
        from human_memory.services.token_service import create_pat

        token_str, _, _ = create_pat(
            account_id=test_account["id"],
            namespace_id=test_account["namespace_id"],
            scopes=["memory:retrieve"],
            name="read-only",
        )
        client.headers["Authorization"] = f"Bearer {token_str}"
        r = client.post("/memory/store", json={"key": "test/doc", "value": 1})
        assert r.status_code == 403
        assert r.json()["detail"]["error"] == "scope_insufficient"

    def test_retrieve_without_retrieve_scope(self, client, test_account):
        from human_memory.services.token_service import create_pat

        token_str, _, _ = create_pat(
            account_id=test_account["id"],
            namespace_id=test_account["namespace_id"],
            scopes=["memory:store"],
            name="write-only",
        )
        client.headers["Authorization"] = f"Bearer {token_str}"
        r = client.post("/memory/retrieve", json={"key": "test/doc"})
        assert r.status_code == 403


class TestAuthFlow:
    def test_magic_link_flow(self, client):
        # Request magic link
        r = client.post("/auth/login", json={"email": "flow@example.com"})
        assert r.status_code == 200
        assert "_dev_link" in r.json()

        # Extract token from dev link
        dev_link = r.json()["_dev_link"]
        token = dev_link.split("token=")[1]

        # Verify (should redirect to dashboard)
        r = client.get(f"/auth/verify?token={token}", follow_redirects=False)
        assert r.status_code == 303
        assert r.headers["location"] == "/dashboard"
        assert "hm_session" in r.cookies

    def test_invalid_magic_link(self, client):
        r = client.get("/auth/verify?token=garbage")
        assert r.status_code == 400

    def test_pat_crud_via_session(self, client):
        from human_memory.utils.csrf import generate_csrf_token

        # Login
        r = client.post("/auth/login", json={"email": "crud@example.com"})
        dev_link = r.json()["_dev_link"]
        token = dev_link.split("token=")[1]
        r = client.get(f"/auth/verify?token={token}", follow_redirects=False)
        session_cookie = r.cookies["hm_session"]
        csrf = generate_csrf_token(session_cookie)

        # Create PAT (JSON POST — uses X-CSRF-Token header)
        r = client.post(
            "/api/tokens",
            json={
                "name": "my-agent",
                "scopes": ["memory:store", "memory:retrieve"],
                "expires_in_days": 30,
            },
            cookies={"hm_session": session_cookie},
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 200
        assert "token" in r.json()
        jti = r.json()["jti"]

        # List PATs
        r = client.get("/api/tokens", cookies={"hm_session": session_cookie})
        assert r.status_code == 200
        assert any(t["jti"] == jti for t in r.json()["tokens"])

        # Revoke PAT (form POST — uses _csrf_token field)
        r = client.post(
            f"/api/tokens/{jti}/revoke",
            cookies={"hm_session": session_cookie},
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 200
        assert r.json()["status"] == "revoked"

        # Verify removed from list
        r = client.get("/api/tokens", cookies={"hm_session": session_cookie})
        assert not any(t["jti"] == jti for t in r.json()["tokens"])

    def test_unauthenticated_api_tokens(self, client):
        r = client.post(
            "/api/tokens",
            json={
                "name": "test",
                "scopes": ["memory:store"],
                "expires_in_days": 30,
            },
        )
        # No session → CSRF check rejects with 403
        assert r.status_code == 403


class TestDevLinkGuard:
    """Verify _dev_link is fail-closed in production (HTTPS + no SMTP)."""

    def test_dev_link_returned_in_dev_mode(self, client):
        """When BASE_URL is HTTP (dev), _dev_link should be returned."""
        # Default test config uses http://localhost:8000
        r = client.post("/auth/login", json={"email": "devtest@example.com"})
        assert r.status_code == 200
        assert "_dev_link" in r.json()

    def test_503_when_https_no_smtp(self, client, monkeypatch):
        """When BASE_URL is HTTPS and SMTP not configured, return 503."""
        import human_memory.routers.auth as auth_module

        monkeypatch.setattr(auth_module.settings, "BASE_URL", "https://memory.example.com")
        monkeypatch.setattr(auth_module.settings, "SMTP_PASSWORD", "")

        r = client.post("/auth/login", json={"email": "prod@example.com"})
        assert r.status_code == 503
        assert "not configured" in r.json()["detail"]

    def test_email_sent_when_https_with_smtp(self, client, monkeypatch):
        """When BASE_URL is HTTPS and SMTP configured, email is sent (no _dev_link)."""
        import human_memory.routers.auth as auth_module
        from unittest.mock import AsyncMock

        monkeypatch.setattr(auth_module.settings, "BASE_URL", "https://memory.example.com")
        monkeypatch.setattr(auth_module.settings, "SMTP_PASSWORD", "fake-resend-key")
        monkeypatch.setattr(auth_module, "is_smtp_configured", lambda: True)
        monkeypatch.setattr(auth_module, "send_magic_link_email", AsyncMock(return_value=True))

        r = client.post("/auth/login", json={"email": "smtp@example.com"})
        assert r.status_code == 200
        assert "_dev_link" not in r.json()
        assert r.json()["status"] == "magic_link_sent"


class TestNamespaceIsolationHTTP:
    """Critical invariant: two tokens from different accounts cannot see each other's data."""

    def _make_authed_token(self, email):
        """Create an account + full-scope PAT and return (token_str, account)."""
        from human_memory.services.account_service import create_account
        from human_memory.services.token_service import create_pat

        acct = create_account(email)
        token_str, _, _ = create_pat(
            account_id=acct["id"],
            namespace_id=acct["namespace_id"],
            scopes=["memory:store", "memory:retrieve", "memory:list", "memory:search"],
            name=f"pat-{email}",
        )
        return token_str, acct

    def test_store_retrieve_isolated(self, client):
        """User A's documents are invisible to User B via the HTTP API."""
        token_a, _ = self._make_authed_token("alice@example.com")
        token_b, _ = self._make_authed_token("bob@example.com")

        # Alice stores a document
        client.headers["Authorization"] = f"Bearer {token_a}"
        r = client.post("/memory/store", json={"key": "shared/key", "value": {"owner": "alice"}})
        assert r.status_code == 200

        # Bob stores a document at the same key
        client.headers["Authorization"] = f"Bearer {token_b}"
        r = client.post("/memory/store", json={"key": "shared/key", "value": {"owner": "bob"}})
        assert r.status_code == 200

        # Bob retrieves — should see his own data, not Alice's
        r = client.post("/memory/retrieve", json={"key": "shared/key"})
        assert r.status_code == 200
        assert r.json()["value"]["owner"] == "bob"

        # Alice retrieves — should see her own data
        client.headers["Authorization"] = f"Bearer {token_a}"
        r = client.post("/memory/retrieve", json={"key": "shared/key"})
        assert r.status_code == 200
        assert r.json()["value"]["owner"] == "alice"

    def test_list_isolated(self, client):
        """User A's keys do not appear in User B's list."""
        token_a, _ = self._make_authed_token("carol@example.com")
        token_b, _ = self._make_authed_token("dave@example.com")

        # Carol stores
        client.headers["Authorization"] = f"Bearer {token_a}"
        client.post("/memory/store", json={"key": "test/carol-only", "value": 1})

        # Dave lists — should be empty
        client.headers["Authorization"] = f"Bearer {token_b}"
        r = client.post("/memory/list", json={})
        assert r.status_code == 200
        assert r.json()["total_count"] == 0
        assert r.json()["keys"] == []

    def test_delete_isolated(self, client):
        """Deleting a key in namespace A does not affect namespace B."""
        token_a, acct_a = self._make_authed_token("eve@example.com")
        token_b, _ = self._make_authed_token("frank@example.com")

        # Both users store at the same key
        client.headers["Authorization"] = f"Bearer {token_a}"
        client.post("/memory/store", json={"key": "shared/deleteme", "value": {"v": 1}})
        client.headers["Authorization"] = f"Bearer {token_b}"
        client.post("/memory/store", json={"key": "shared/deleteme", "value": {"v": 2}})

        # Delete via service layer (delete is human-only, not in API)
        from human_memory.services.memory_service import delete_key

        delete_key(acct_a["namespace_id"], "shared/deleteme")

        # Eve's doc is gone
        client.headers["Authorization"] = f"Bearer {token_a}"
        r = client.post("/memory/retrieve", json={"key": "shared/deleteme"})
        assert r.json()["found"] is False

        # Frank's doc is untouched
        client.headers["Authorization"] = f"Bearer {token_b}"
        r = client.post("/memory/retrieve", json={"key": "shared/deleteme"})
        assert r.json()["found"] is True
        assert r.json()["value"]["v"] == 2

    def test_search_isolated(self, client):
        """Search results are confined to the caller's namespace."""
        token_a, _ = self._make_authed_token("gina@example.com")
        token_b, _ = self._make_authed_token("hank@example.com")

        # Gina stores a searchable document
        client.headers["Authorization"] = f"Bearer {token_a}"
        client.post(
            "/memory/store",
            json={"key": "test/secret", "value": {"content": "classified zebra data"}},
        )

        # Hank searches for Gina's content
        client.headers["Authorization"] = f"Bearer {token_b}"
        r = client.post("/memory/search", json={"query": "zebra"})
        assert r.status_code == 200
        assert r.json()["total_results"] == 0

    def test_briefing_isolated(self, client):
        """Briefing only reflects the caller's namespace."""
        token_a, _ = self._make_authed_token("iris@example.com")
        token_b, _ = self._make_authed_token("jack@example.com")

        # Iris stores 3 documents
        client.headers["Authorization"] = f"Bearer {token_a}"
        for i in range(3):
            client.post("/memory/store", json={"key": f"iris/doc{i}", "value": i})

        # Jack's briefing should show 0 documents
        client.headers["Authorization"] = f"Bearer {token_b}"
        r = client.post("/memory/briefing", json={})
        assert r.status_code == 200
        assert r.json()["total_documents"] == 0

        # Iris's briefing should show 3 documents
        client.headers["Authorization"] = f"Bearer {token_a}"
        r = client.post("/memory/briefing", json={})
        assert r.status_code == 200
        assert r.json()["total_documents"] == 3


class TestRevokedTokenHTTP:
    """Validates the full auth chain rejects revoked tokens at the HTTP layer."""

    def test_revoked_pat_rejected(self, client, test_account):
        """Create a PAT, use it successfully, revoke it, verify rejection."""
        from human_memory.services.token_service import (
            create_pat,
            list_pats_for_account,
            revoke_token,
        )

        token_str, jti, _ = create_pat(
            account_id=test_account["id"],
            namespace_id=test_account["namespace_id"],
            scopes=["memory:store", "memory:retrieve"],
            name="soon-revoked",
        )

        # Use the token — should work
        client.headers["Authorization"] = f"Bearer {token_str}"
        r = client.post("/memory/store", json={"key": "test/before-revoke", "value": {"v": 1}})
        assert r.status_code == 200

        # Revoke it
        pats = list_pats_for_account(test_account["id"])
        pat = next(p for p in pats if p["jti"] == jti)
        revoke_token(jti, pat["expires_at"])

        # Try to use it again — should be 401
        r = client.post("/memory/store", json={"key": "test/after-revoke", "value": {"v": 2}})
        assert r.status_code == 401

    def test_revoked_pat_cannot_retrieve(self, client, test_account):
        """Revoked token also rejected for retrieve, not just store."""
        from human_memory.services.token_service import (
            create_pat,
            list_pats_for_account,
            revoke_token,
        )

        token_str, jti, _ = create_pat(
            account_id=test_account["id"],
            namespace_id=test_account["namespace_id"],
            scopes=["memory:store", "memory:retrieve"],
            name="revoke-read-test",
        )

        # Store something with a valid token first
        client.headers["Authorization"] = f"Bearer {token_str}"
        client.post("/memory/store", json={"key": "test/read-target", "value": {"v": 1}})

        # Revoke
        pats = list_pats_for_account(test_account["id"])
        pat = next(p for p in pats if p["jti"] == jti)
        revoke_token(jti, pat["expires_at"])

        # Retrieve should fail
        r = client.post("/memory/retrieve", json={"key": "test/read-target"})
        assert r.status_code == 401


class TestQuotaEnforcementHTTP:
    """Validates quota errors propagate correctly through the full HTTP stack."""

    def test_document_too_large(self, authed_client, monkeypatch):
        """Document exceeding size limit returns 413 with correct error code."""
        # Lower the limit to make testing feasible
        monkeypatch.setattr(
            "human_memory.services.namespace_service.settings.DOCUMENT_MAX_BYTES", 100
        )

        client, _ = authed_client
        r = client.post(
            "/memory/store",
            json={
                "key": "test/huge",
                "value": {"data": "x" * 200},
            },
        )
        assert r.status_code == 413
        assert r.json()["error"] == "document_too_large"

    def test_document_count_exceeded(self, authed_client, monkeypatch):
        """Exceeding document count limit returns 413 with correct error code."""
        # Lower the limit to make testing feasible
        monkeypatch.setattr(
            "human_memory.services.namespace_service.settings.NAMESPACE_MAX_DOCUMENTS", 3
        )

        client, _ = authed_client
        for i in range(3):
            r = client.post("/memory/store", json={"key": f"test/doc-{i:03d}", "value": i})
            assert r.status_code == 200

        # Fourth document should be rejected
        r = client.post("/memory/store", json={"key": "test/doc-003", "value": 3})
        assert r.status_code == 413
        assert r.json()["error"] == "document_count_exceeded"

    def test_namespace_byte_quota_exceeded(self, authed_client, monkeypatch):
        """Exceeding namespace byte quota returns 413 with correct error code."""
        # Set a tiny byte quota
        monkeypatch.setattr(
            "human_memory.services.namespace_service.settings.NAMESPACE_MAX_BYTES", 50
        )
        monkeypatch.setattr(
            "human_memory.services.namespace_service.settings.DOCUMENT_MAX_BYTES", 256 * 1024
        )

        client, _ = authed_client
        # First store should work (small doc)
        r = client.post("/memory/store", json={"key": "test/fill", "value": "a" * 20})
        assert r.status_code == 200

        # Second store should exceed byte quota
        r = client.post("/memory/store", json={"key": "test/overflow", "value": "b" * 40})
        assert r.status_code == 413
        assert r.json()["error"] == "quota_exceeded"


class TestBriefingHTTP:
    """Integration tests for POST /memory/briefing through the full HTTP stack."""

    def test_briefing_empty_namespace(self, authed_client):
        client, _ = authed_client
        r = client.post("/memory/briefing")
        assert r.status_code == 200
        data = r.json()
        assert data["total_documents"] == 0
        assert data["total_bytes"] == 0
        assert data["last_activity"] is None
        assert data["top_prefixes"] == []
        assert data["recent_keys"] == []
        assert "quota" in data

    def test_briefing_with_data(self, authed_client):
        client, _ = authed_client
        client.post("/memory/store", json={"key": "travel/miami/plan", "value": {"v": 1}})
        client.post("/memory/store", json={"key": "travel/paris/plan", "value": {"v": 2}})
        client.post("/memory/store", json={"key": "work/notes", "value": {"v": 3}})

        r = client.post("/memory/briefing")
        assert r.status_code == 200
        data = r.json()
        assert data["total_documents"] == 3
        assert data["total_bytes"] > 0
        assert data["last_activity"] is not None
        assert len(data["top_prefixes"]) == 2
        assert len(data["recent_keys"]) == 3

    def test_briefing_requires_list_scope(self, client, test_account):
        """Briefing requires memory:list scope."""
        from human_memory.services.token_service import create_pat

        token_str, _, _ = create_pat(
            account_id=test_account["id"],
            namespace_id=test_account["namespace_id"],
            scopes=["memory:store"],
            name="store-only-token",
            expires_in_days=30,
        )
        client.headers["Authorization"] = f"Bearer {token_str}"
        r = client.post("/memory/briefing")
        assert r.status_code == 403

    def test_briefing_no_auth(self, client):
        r = client.post("/memory/briefing")
        assert r.status_code == 401


class TestSearchHTTP:
    """Integration tests for POST /memory/search through the full HTTP stack."""

    @staticmethod
    def _make_search_client(client, test_account):
        """Create a PAT with memory:search scope and return an authed client."""
        from human_memory.services.token_service import create_pat

        token_str, _, _ = create_pat(
            account_id=test_account["id"],
            namespace_id=test_account["namespace_id"],
            scopes=["memory:store", "memory:retrieve", "memory:list", "memory:search"],
            name="search-test-token",
            expires_in_days=30,
        )
        client.headers["Authorization"] = f"Bearer {token_str}"
        return client

    def test_search_success(self, client, test_account):
        c = self._make_search_client(client, test_account)
        c.post(
            "/memory/store",
            json={"key": "test/doc", "value": {"content": "quantum computing research"}},
        )
        r = c.post("/memory/search", json={"query": "quantum"})
        assert r.status_code == 200
        data = r.json()
        assert data["total_results"] == 1
        assert data["results"][0]["key"] == "test/doc"
        assert "snippet" in data["results"][0]
        assert "value" not in data["results"][0]

    def test_search_no_results(self, client, test_account):
        c = self._make_search_client(client, test_account)
        c.post("/memory/store", json={"key": "test/doc", "value": {"content": "hello world"}})
        r = c.post("/memory/search", json={"query": "nonexistent_xyz"})
        assert r.status_code == 200
        assert r.json()["total_results"] == 0

    def test_search_empty_query_rejected(self, client, test_account):
        c = self._make_search_client(client, test_account)
        r = c.post("/memory/search", json={"query": ""})
        assert r.status_code == 422

    def test_search_requires_search_scope(self, authed_client):
        """Token with only store/retrieve/list scopes cannot search (v2 §6.4)."""
        client, _ = authed_client
        # authed_client has store, retrieve, list — but NOT search
        r = client.post("/memory/search", json={"query": "test"})
        assert r.status_code == 403
        assert r.json()["detail"]["error"] == "scope_insufficient"

    def test_search_no_auth(self, client):
        r = client.post("/memory/search", json={"query": "test"})
        assert r.status_code == 401

    def test_search_namespace_isolation(self, client, test_account):
        """Search must never return results from other namespaces."""
        from human_memory.services.account_service import create_account
        from human_memory.services.token_service import create_pat

        # User A stores a document
        c_a = self._make_search_client(client, test_account)
        c_a.post(
            "/memory/store",
            json={"key": "test/secret", "value": {"content": "classified data alpha"}},
        )

        # User B creates account and searches
        account_b = create_account("userb@example.com")
        token_b, _, _ = create_pat(
            account_id=account_b["id"],
            namespace_id=account_b["namespace_id"],
            scopes=["memory:store", "memory:search"],
            name="b-token",
            expires_in_days=30,
        )
        from fastapi.testclient import TestClient
        from human_memory.main import app

        client_b = TestClient(app)
        client_b.headers["Authorization"] = f"Bearer {token_b}"
        r = client_b.post("/memory/search", json={"query": "classified"})
        assert r.status_code == 200
        assert r.json()["total_results"] == 0


class TestPrefixScopingHTTP:
    """End-to-end tests for prefix scoped tokens through the HTTP API."""

    def _make_scoped_client(self, test_account, prefixes):
        from human_memory.services.token_service import create_pat
        from fastapi.testclient import TestClient
        from human_memory.main import app

        token_str, _, _ = create_pat(
            account_id=test_account["id"],
            namespace_id=test_account["namespace_id"],
            scopes=["memory:store", "memory:retrieve", "memory:list", "memory:search"],
            name="prefix-scoped",
            expires_in_days=30,
            prefixes=prefixes,
        )
        c = TestClient(app)
        c.headers["Authorization"] = f"Bearer {token_str}"
        return c

    def test_store_within_prefix(self, test_account):
        c = self._make_scoped_client(test_account, ["travel/"])
        r = c.post("/memory/store", json={"key": "travel/plan", "value": {"x": 1}})
        assert r.status_code == 200
        assert r.json()["status"] == "stored"

    def test_store_outside_prefix_rejected(self, test_account):
        c = self._make_scoped_client(test_account, ["travel/"])
        r = c.post("/memory/store", json={"key": "secret/plan", "value": {"x": 1}})
        assert r.status_code == 403
        assert r.json()["error"] == "prefix_not_allowed"
        assert "allowed_prefixes" in r.json()

    def test_retrieve_within_prefix(self, test_account):
        c = self._make_scoped_client(test_account, ["travel/"])
        c.post("/memory/store", json={"key": "travel/plan", "value": {"x": 1}})
        r = c.post("/memory/retrieve", json={"key": "travel/plan"})
        assert r.status_code == 200
        assert r.json()["found"] is True

    def test_retrieve_outside_prefix_rejected(self, test_account):
        # Store with full-access first
        from human_memory.services.memory_service import store

        store(test_account["namespace_id"], "secret/plan", {"x": 1})

        c = self._make_scoped_client(test_account, ["travel/"])
        r = c.post("/memory/retrieve", json={"key": "secret/plan"})
        assert r.status_code == 403
        assert r.json()["error"] == "prefix_not_allowed"

    def test_list_silently_filtered(self, test_account):
        from human_memory.services.memory_service import store

        ns = test_account["namespace_id"]
        store(ns, "travel/plan", {"x": 1})
        store(ns, "work/tasks", {"x": 2})
        store(ns, "secret/data", {"x": 3})

        c = self._make_scoped_client(test_account, ["travel/"])
        r = c.post("/memory/list", json={})
        assert r.status_code == 200
        data = r.json()
        assert data["total_count"] == 1
        keys = [k["key"] for k in data["keys"]]
        assert keys == ["travel/plan"]

    def test_search_filtered_by_prefix(self, test_account):
        from human_memory.services.memory_service import store

        ns = test_account["namespace_id"]
        store(ns, "travel/plan", {"content": "beach vacation"})
        store(ns, "secret/plan", {"content": "beach house"})

        c = self._make_scoped_client(test_account, ["travel/"])
        r = c.post("/memory/search", json={"query": "beach"})
        assert r.status_code == 200
        data = r.json()
        keys = [res["key"] for res in data["results"]]
        assert "travel/plan" in keys
        assert "secret/plan" not in keys

    def test_briefing_filtered_by_prefix(self, test_account):
        from human_memory.services.memory_service import store

        ns = test_account["namespace_id"]
        store(ns, "travel/plan", {"x": 1})
        store(ns, "travel/budget", {"x": 2})
        store(ns, "work/tasks", {"x": 3})

        c = self._make_scoped_client(test_account, ["travel/"])
        r = c.post("/memory/briefing", json={})
        assert r.status_code == 200
        data = r.json()
        assert data["total_documents"] == 2

    def test_full_access_token_unaffected(self, authed_client):
        """Token without prefixes has full access (backward compat)."""
        client, _ = authed_client
        r = client.post("/memory/store", json={"key": "any/key", "value": {"x": 1}})
        assert r.status_code == 200
        assert r.json()["status"] == "stored"

    def test_create_pat_with_prefixes_via_api(self, client, test_account):
        from human_memory.services.account_service import create_session
        from human_memory.utils.csrf import generate_csrf_token

        session = create_session(test_account["id"])
        client.cookies.set("hm_session", session["session_id"])
        csrf = generate_csrf_token(session["session_id"])
        r = client.post(
            "/api/tokens",
            json={
                "name": "prefixed-token",
                "scopes": ["memory:store"],
                "prefixes": ["travel/"],
                "expires_in_days": 30,
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 200
        data = r.json()
        assert data["prefixes"] == ["travel/"]
        assert "token" in data


class TestBulkDeleteHTTP:
    """Integration tests for bulk delete from dashboard browse UI."""

    def _dashboard_client(self, account):
        """Create a test client with a valid dashboard session cookie + CSRF token."""
        from human_memory.services.account_service import create_session
        from human_memory.utils.csrf import generate_csrf_token
        from fastapi.testclient import TestClient
        from human_memory.main import app

        session = create_session(account["id"])
        client = TestClient(app)
        client.cookies.set("hm_session", session["session_id"])
        csrf_token = generate_csrf_token(session["session_id"])
        return client, csrf_token

    def test_bulk_delete_with_prefix(self, authed_client):
        client, account = authed_client

        # Store docs via API
        client.post("/memory/store", json={"key": "travel/tokyo/flights", "value": {"v": 1}})
        client.post("/memory/store", json={"key": "travel/tokyo/food", "value": {"v": 2}})
        client.post("/memory/store", json={"key": "work/notes", "value": {"v": 3}})

        # Bulk delete via dashboard
        dc, csrf = self._dashboard_client(account)
        r = dc.post(
            "/dashboard/browse/delete",
            data={"prefix": "travel/tokyo/", "_csrf_token": csrf},
            follow_redirects=False,
        )
        assert r.status_code == 303
        assert "deleted=2" in r.headers["location"]

        # Verify travel docs gone, work doc remains
        r = client.post("/memory/retrieve", json={"key": "travel/tokyo/flights"})
        assert r.json()["found"] is False
        r = client.post("/memory/retrieve", json={"key": "work/notes"})
        assert r.json()["found"] is True

    def test_bulk_delete_all(self, authed_client):
        client, account = authed_client

        client.post("/memory/store", json={"key": "aaa/doc", "value": {"v": 1}})
        client.post("/memory/store", json={"key": "bbb/doc", "value": {"v": 2}})

        dc, csrf = self._dashboard_client(account)
        r = dc.post(
            "/dashboard/browse/delete",
            data={"delete_all": "true", "_csrf_token": csrf},
            follow_redirects=False,
        )
        assert r.status_code == 303
        assert "deleted=2" in r.headers["location"]

        r = client.post("/memory/list", json={})
        assert r.json()["total_count"] == 0

    def test_bulk_delete_requires_session(self, client):
        r = client.post(
            "/dashboard/browse/delete",
            data={"prefix": "test/"},
            follow_redirects=False,
        )
        # Should fail CSRF (no session) — 403
        assert r.status_code == 403

    def test_browse_page_renders_with_data(self, authed_client):
        """Browse page should render without template errors (catches Jinja2 syntax issues)."""
        client, account = authed_client
        client.post("/memory/store", json={"key": "test/doc", "value": {"v": 1}})

        dc, _ = self._dashboard_client(account)
        # Unfiltered browse
        r = dc.get("/dashboard/browse")
        assert r.status_code == 200
        assert "test/doc" in r.text

        # Filtered browse (exercises the delete button with prefix)
        r = dc.get("/dashboard/browse?prefix=test/")
        assert r.status_code == 200
        assert "Delete" in r.text

        # With deleted_count banner
        r = dc.get("/dashboard/browse?deleted=3")
        assert r.status_code == 200
        assert "Deleted 3" in r.text


class TestCSRFProtection:
    """Integration tests for CSRF token enforcement."""

    def _session_client(self, account):
        from human_memory.services.account_service import create_session
        from human_memory.utils.csrf import generate_csrf_token
        from fastapi.testclient import TestClient
        from human_memory.main import app

        session = create_session(account["id"])
        client = TestClient(app)
        client.cookies.set("hm_session", session["session_id"])
        csrf_token = generate_csrf_token(session["session_id"])
        return client, csrf_token, session["session_id"]

    def test_post_without_csrf_token_returns_403(self, authed_client):
        """POST with session but no CSRF token → 403."""
        _, account = authed_client
        dc, _, _ = self._session_client(account)
        # Try to logout without CSRF token
        r = dc.post("/auth/logout", follow_redirects=False)
        assert r.status_code == 403

    def test_post_with_wrong_csrf_token_returns_403(self, authed_client):
        """POST with session + wrong CSRF token → 403."""
        _, account = authed_client
        dc, _, _ = self._session_client(account)
        r = dc.post(
            "/auth/logout",
            data={"_csrf_token": "wrong-token-value"},
            follow_redirects=False,
        )
        assert r.status_code == 403

    def test_post_with_valid_csrf_token_succeeds(self, authed_client):
        """POST with session + correct CSRF token → success (303 redirect for logout)."""
        _, account = authed_client
        dc, csrf, _ = self._session_client(account)
        r = dc.post(
            "/auth/logout",
            data={"_csrf_token": csrf},
            follow_redirects=False,
        )
        assert r.status_code == 303

    def test_get_sets_csrf_cookie(self, authed_client):
        """GET with session should set hm_csrf cookie."""
        _, account = authed_client
        dc, expected_csrf, _ = self._session_client(account)
        r = dc.get("/dashboard")
        assert r.status_code == 200
        # Cookie should be set by middleware
        assert "hm_csrf" in r.cookies
        assert r.cookies["hm_csrf"] == expected_csrf

    def test_csrf_via_header(self, authed_client):
        """CSRF token sent via X-CSRF-Token header should also work."""
        _client, account = authed_client
        dc, csrf, _ = self._session_client(account)
        # Create a token first so we can revoke it
        r = dc.post(
            "/api/tokens",
            json={"name": "csrf-test", "scopes": ["memory:store"], "expires_in_days": 30},
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 200
        jti = r.json()["jti"]
        # Revoke via form CSRF
        r = dc.post(
            f"/api/tokens/{jti}/revoke",
            data={"_csrf_token": csrf},
        )
        assert r.status_code == 200
        assert r.json()["status"] == "revoked"
