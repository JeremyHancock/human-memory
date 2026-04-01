"""Integration tests for admin API endpoints."""
# pylint: disable=redefined-outer-name

from pathlib import Path

import pytest

import human_memory.middleware.admin_auth as admin_auth_module
import human_memory.routers.admin as admin_router_module
from human_memory.config import VERSION


@pytest.fixture
def admin_client(client, monkeypatch, tmp_path):
    """Client with admin key configured and set."""
    monkeypatch.setattr(admin_auth_module.settings, "ADMIN_API_KEY", "test-admin-key")
    monkeypatch.setattr(admin_router_module.settings, "BACKUP_PATH", str(tmp_path / "backups"))
    client.headers["X-Admin-Key"] = "test-admin-key"
    return client


class TestAdminEndpoints:
    """Test admin API endpoints via HTTP."""

    def test_backup_creates_valid_copy(self, admin_client):
        """POST /admin/backup creates a DB copy."""
        resp = admin_client.post("/admin/backup")
        assert resp.status_code == 200
        data = resp.json()
        assert data["size_bytes"] > 0
        assert "timestamp" in data
        backup_path = Path(data["path"])
        assert backup_path.exists()

    def test_backup_is_valid_sqlite(self, admin_client):
        """The backup file is a valid SQLite database."""
        import sqlite3

        resp = admin_client.post("/admin/backup")
        data = resp.json()
        conn = sqlite3.connect(data["path"])
        try:
            tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            table_names = {t[0] for t in tables}
            assert "memory_entries" in table_names
            assert "accounts" in table_names
        finally:
            conn.close()

    def test_namespace_status(self, admin_client, test_account):
        """GET /admin/namespace/{id}/status returns namespace info."""
        ns_id = test_account["namespace_id"]
        resp = admin_client.get(f"/admin/namespace/{ns_id}/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["namespace_id"] == ns_id
        assert "writable" in data
        assert "total_bytes" in data

    def test_namespace_status_not_found(self, admin_client):
        """GET /admin/namespace/{id}/status returns 404 for unknown namespace."""
        resp = admin_client.get("/admin/namespace/ns_nonexistent/status")
        assert resp.status_code == 404

    def test_freeze_and_thaw(self, admin_client, test_account):
        """POST set-writable can freeze and thaw a namespace."""
        ns_id = test_account["namespace_id"]

        # Freeze
        resp = admin_client.post(f"/admin/namespace/{ns_id}/set-writable", json={"writable": False})
        assert resp.status_code == 200
        assert resp.json()["writable"] is False

        # Thaw
        resp = admin_client.post(f"/admin/namespace/{ns_id}/set-writable", json={"writable": True})
        assert resp.status_code == 200
        assert resp.json()["writable"] is True

    def test_frozen_namespace_rejects_store(self, admin_client, test_account, test_pat):
        """Frozen namespace returns 503 on store via API."""
        ns_id = test_account["namespace_id"]
        token_str = test_pat[0]

        # Freeze
        admin_client.post(f"/admin/namespace/{ns_id}/set-writable", json={"writable": False})

        # Attempt store with bearer token
        resp = admin_client.post(
            "/memory/store",
            json={"key": "test/frozen/doc", "value": {"hello": "world"}},
            headers={"Authorization": f"Bearer {token_str}", "X-Admin-Key": "test-admin-key"},
        )
        assert resp.status_code == 503
        assert resp.json()["error"] == "namespace_frozen"

    def test_admin_endpoints_reject_without_key(self, client):
        """All admin endpoints return 401 when ADMIN_API_KEY is not configured."""
        assert client.post("/admin/backup").status_code == 401
        assert client.get("/admin/namespace/ns_test/status").status_code == 401
        assert (
            client.post(
                "/admin/namespace/ns_test/set-writable", json={"writable": False}
            ).status_code
            == 401
        )


class TestHealthEndpoint:
    """Test enhanced health endpoint."""

    def test_health_returns_expected_fields(self, client):
        """GET /health returns operational info."""
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["version"] == VERSION
        assert "uptime_seconds" in data
        assert "db_size_bytes" in data
        assert "wal_size_bytes" in data
        assert "last_checkpoint" in data
        assert "operations" in data
        assert "status_codes" in data

    def test_health_db_size_is_positive(self, client):
        """DB size should be positive after init."""
        resp = client.get("/health")
        data = resp.json()
        assert data["db_size_bytes"] > 0

    def test_health_includes_email_configured(self, client):
        """GET /health includes email_configured field."""
        resp = client.get("/health")
        data = resp.json()
        assert "email_configured" in data
        # Test env has no SMTP_PASSWORD set
        assert data["email_configured"] is False


class TestObservabilityCounters:
    """Test request counters exposed via /health."""

    def test_store_increments_counter(self, authed_client):
        """A store request increments the store operation counter."""
        client, _account = authed_client
        before = client.get("/health").json()["operations"].get("store", 0)
        client.post("/memory/store", json={"key": "test/obs/doc", "value": {"a": 1}})
        after = client.get("/health").json()["operations"].get("store", 0)
        assert after == before + 1

    def test_retrieve_increments_counter(self, authed_client):
        """A retrieve request increments the retrieve operation counter."""
        client, _account = authed_client
        before = client.get("/health").json()["operations"].get("retrieve", 0)
        client.post("/memory/retrieve", json={"key": "test/obs/doc"})
        after = client.get("/health").json()["operations"].get("retrieve", 0)
        assert after == before + 1

    def test_status_2xx_increments(self, client):
        """Successful requests increment the 2xx counter."""
        before = client.get("/health").json()["status_codes"].get("2xx", 0)
        client.get("/health")
        after = client.get("/health").json()["status_codes"].get("2xx", 0)
        # 'before' read is itself a 2xx, plus the middle /health, plus the 'after' read = 3 more
        assert after >= before + 2

    def test_status_4xx_increments(self, client):
        """Unauthorized requests increment the 4xx counter."""
        before = client.get("/health").json()["status_codes"].get("4xx", 0)
        client.post("/memory/store", json={"key": "test/obs/doc", "value": {"a": 1}})
        after = client.get("/health").json()["status_codes"].get("4xx", 0)
        assert after == before + 1
