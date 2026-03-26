"""Unit tests for admin auth and namespace freeze/thaw."""

import pytest

import human_memory.middleware.admin_auth as admin_auth_module
import human_memory.routers.admin as admin_router_module


class TestAdminAuth:
    """Test the admin auth dependency."""

    def test_reject_missing_key_when_not_configured(self, client):
        """When ADMIN_API_KEY is empty, return 401."""
        resp = client.post("/admin/backup")
        assert resp.status_code == 401
        assert resp.json()["detail"]["error"] == "unauthorized"

    def test_reject_wrong_key(self, client, monkeypatch):
        """When ADMIN_API_KEY is set but wrong key provided, return 401."""
        monkeypatch.setattr(admin_auth_module.settings, "ADMIN_API_KEY", "correct-key")
        resp = client.post("/admin/backup", headers={"X-Admin-Key": "wrong-key"})
        assert resp.status_code == 401

    def test_reject_missing_header(self, client, monkeypatch):
        """When ADMIN_API_KEY is set but no header provided, return 401."""
        monkeypatch.setattr(admin_auth_module.settings, "ADMIN_API_KEY", "correct-key")
        resp = client.post("/admin/backup")
        assert resp.status_code == 401

    def test_accept_correct_key(self, client, monkeypatch, tmp_path):
        """When correct key is provided, request succeeds."""
        monkeypatch.setattr(admin_auth_module.settings, "ADMIN_API_KEY", "correct-key")
        monkeypatch.setattr(admin_router_module.settings, "BACKUP_PATH", str(tmp_path / "backups"))
        resp = client.post("/admin/backup", headers={"X-Admin-Key": "correct-key"})
        assert resp.status_code == 200


class TestNamespaceFreeze:
    """Test namespace freeze/thaw via service layer."""

    def test_set_writable_false_freezes(self, test_account):
        """Freezing a namespace sets writable to False."""
        from human_memory.services.namespace_service import set_namespace_writable

        ns_id = test_account["namespace_id"]
        result = set_namespace_writable(ns_id, False)
        assert result is not None
        assert result["writable"] is False

    def test_set_writable_true_thaws(self, test_account):
        """Thawing a frozen namespace restores writable."""
        from human_memory.services.namespace_service import set_namespace_writable

        ns_id = test_account["namespace_id"]
        set_namespace_writable(ns_id, False)
        result = set_namespace_writable(ns_id, True)
        assert result is not None
        assert result["writable"] is True

    def test_set_writable_nonexistent_namespace(self):
        """Setting writable on a nonexistent namespace returns None."""
        from human_memory.services.namespace_service import set_namespace_writable

        result = set_namespace_writable("ns_nonexistent", False)
        assert result is None

    def test_frozen_namespace_blocks_store(self, test_account):
        """Storing to a frozen namespace raises MemoryOperationError."""
        from human_memory.services.namespace_service import set_namespace_writable
        from human_memory.services.memory_service import store, MemoryOperationError

        ns_id = test_account["namespace_id"]
        set_namespace_writable(ns_id, False)
        with pytest.raises(MemoryOperationError) as exc_info:
            store(
                namespace_id=ns_id,
                key="test/frozen/doc",
                value={"hello": "world"},
                metadata=None,
                if_revision=None,
                issuer_id="human-memory",
                token_jti="pat_test",
            )
        assert exc_info.value.error_code == "namespace_frozen"
