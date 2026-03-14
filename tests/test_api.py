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
        assert "prompt" in r.json()
        assert "memory/store" in r.json()["prompt"]


class TestMemoryStoreAPI:
    def test_store_success(self, authed_client):
        client, _ = authed_client
        r = client.post("/memory/store", json={
            "key": "test/hello",
            "value": {"msg": "world"},
        })
        assert r.status_code == 200
        data = r.json()
        assert data["status"] == "stored"
        assert data["revision"] == 1

    def test_store_with_metadata(self, authed_client):
        client, _ = authed_client
        r = client.post("/memory/store", json={
            "key": "test/meta",
            "value": {"v": 1},
            "metadata": {"producer": "test"},
        })
        assert r.status_code == 200

    def test_store_invalid_key(self, authed_client):
        client, _ = authed_client
        r = client.post("/memory/store", json={
            "key": "INVALID!",
            "value": {"v": 1},
        })
        assert r.status_code == 422

    def test_store_no_auth(self, client):
        r = client.post("/memory/store", json={
            "key": "test/noauth",
            "value": {"v": 1},
        })
        assert r.status_code == 401

    def test_store_revision_conflict(self, authed_client):
        client, _ = authed_client
        client.post("/memory/store", json={"key": "test/rev", "value": {"v": 1}})
        r = client.post("/memory/store", json={
            "key": "test/rev",
            "value": {"v": 2},
            "if_revision": 99,
        })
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
        # Login
        r = client.post("/auth/login", json={"email": "crud@example.com"})
        dev_link = r.json()["_dev_link"]
        token = dev_link.split("token=")[1]
        r = client.get(f"/auth/verify?token={token}", follow_redirects=False)
        session_cookie = r.cookies["hm_session"]

        # Create PAT
        r = client.post("/api/tokens", json={
            "name": "my-agent",
            "scopes": ["memory:store", "memory:retrieve"],
            "expires_in_days": 30,
        }, cookies={"hm_session": session_cookie})
        assert r.status_code == 200
        assert "token" in r.json()
        jti = r.json()["jti"]

        # List PATs
        r = client.get("/api/tokens", cookies={"hm_session": session_cookie})
        assert r.status_code == 200
        assert any(t["jti"] == jti for t in r.json()["tokens"])

        # Revoke PAT
        r = client.post(f"/api/tokens/{jti}/revoke", cookies={"hm_session": session_cookie})
        assert r.status_code == 200
        assert r.json()["status"] == "revoked"

        # Verify removed from list
        r = client.get("/api/tokens", cookies={"hm_session": session_cookie})
        assert not any(t["jti"] == jti for t in r.json()["tokens"])

    def test_unauthenticated_api_tokens(self, client):
        r = client.post("/api/tokens", json={
            "name": "test", "scopes": ["memory:store"], "expires_in_days": 30,
        })
        assert r.status_code == 401
