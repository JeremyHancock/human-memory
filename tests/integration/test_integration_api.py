"""Integration tests for AC integration endpoints (account-check, account-create, revoke)."""
# pylint: disable=redefined-outer-name

import pytest


AC_SERVICE_KEY = "test-ac-service-key-for-testing"


@pytest.fixture
def service_client(client, monkeypatch):
    """Test client with AC_SERVICE_KEY configured and Authorization header set."""
    import human_memory.middleware.service_auth as sa_mod
    from human_memory.config import Settings

    monkeypatch.setenv("AC_SERVICE_KEY", AC_SERVICE_KEY)
    new_settings = Settings()
    monkeypatch.setattr("human_memory.config.settings", new_settings)
    monkeypatch.setattr(sa_mod, "settings", new_settings)

    client.headers["Authorization"] = f"Bearer {AC_SERVICE_KEY}"
    return client


TEST_HASH = "a" * 64


class TestAccountCheck:
    def test_nonexistent_returns_false(self, service_client):
        resp = service_client.post(
            "/integration/account-check",
            json={
                "standard_version": "1.0",
                "ac_human_id_hash": TEST_HASH,
                "consent_ref": "pol_test",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["exists"] is False
        assert data["service_account_id"] is None

    def test_existing_returns_true(self, service_client):
        # Create first
        service_client.post(
            "/integration/account-create",
            json={
                "standard_version": "1.0",
                "ac_human_id_hash": TEST_HASH,
                "consent_ref": "pol_test",
            },
        )
        # Check
        resp = service_client.post(
            "/integration/account-check",
            json={
                "standard_version": "1.0",
                "ac_human_id_hash": TEST_HASH,
                "consent_ref": "pol_test",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["exists"] is True
        assert data["service_account_id"] is not None
        assert data["service_account_id"].startswith("ns_")
        assert data["account_status"] == "active"

    def test_rejects_unsupported_version(self, service_client):
        resp = service_client.post(
            "/integration/account-check",
            json={
                "standard_version": "2.0",
                "ac_human_id_hash": TEST_HASH,
                "consent_ref": "pol_test",
            },
        )
        assert resp.status_code == 422
        assert resp.json()["detail"]["error"] == "unsupported_standard_version"


class TestAccountCreate:
    def test_creates_new_account(self, service_client):
        resp = service_client.post(
            "/integration/account-create",
            json={
                "standard_version": "1.0",
                "ac_human_id_hash": TEST_HASH,
                "consent_ref": "pol_test",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["created"] is True
        assert data["service_account_id"].startswith("ns_")

    def test_idempotent_returns_same_namespace(self, service_client):
        resp1 = service_client.post(
            "/integration/account-create",
            json={
                "standard_version": "1.0",
                "ac_human_id_hash": TEST_HASH,
                "consent_ref": "pol_test",
            },
        )
        ns1 = resp1.json()["service_account_id"]

        resp2 = service_client.post(
            "/integration/account-create",
            json={
                "standard_version": "1.0",
                "ac_human_id_hash": TEST_HASH,
                "consent_ref": "pol_test2",
            },
        )
        data2 = resp2.json()
        assert data2["created"] is False
        assert data2["service_account_id"] == ns1

    def test_different_hashes_get_different_namespaces(self, service_client):
        resp1 = service_client.post(
            "/integration/account-create",
            json={
                "standard_version": "1.0",
                "ac_human_id_hash": "a" * 64,
                "consent_ref": "pol_test",
            },
        )
        resp2 = service_client.post(
            "/integration/account-create",
            json={
                "standard_version": "1.0",
                "ac_human_id_hash": "b" * 64,
                "consent_ref": "pol_test",
            },
        )
        assert resp1.json()["service_account_id"] != resp2.json()["service_account_id"]

    def test_rejects_unsupported_version(self, service_client):
        resp = service_client.post(
            "/integration/account-create",
            json={
                "standard_version": "99.0",
                "ac_human_id_hash": TEST_HASH,
                "consent_ref": "pol_test",
            },
        )
        assert resp.status_code == 422


class TestRevoke:
    def test_revokes_consent_ref(self, service_client):
        resp = service_client.post(
            "/integration/revoke",
            json={
                "standard_version": "1.0",
                "consent_ref": "pol_revoke_me",
                "revoked_at": "2026-03-25T12:00:00Z",
                "reason": "human_revoked",
                "correlation_id": "rev_test001",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["acknowledged"] is True
        assert data["correlation_id"] == "rev_test001"
        assert "T" in data["effective_at"]

    def test_idempotent_revoke(self, service_client):
        body = {
            "standard_version": "1.0",
            "consent_ref": "pol_idem_revoke",
            "revoked_at": "2026-03-25T12:00:00Z",
            "reason": "human_revoked",
            "correlation_id": "rev_idem001",
        }
        resp1 = service_client.post("/integration/revoke", json=body)
        resp2 = service_client.post("/integration/revoke", json=body)
        assert resp1.status_code == 200
        assert resp2.status_code == 200

    def test_revoked_ref_appears_in_db(self, service_client):
        service_client.post(
            "/integration/revoke",
            json={
                "standard_version": "1.0",
                "consent_ref": "pol_check_db",
                "revoked_at": "2026-03-25T12:00:00Z",
                "reason": "human_revoked",
                "correlation_id": "rev_db001",
            },
        )
        from human_memory.database import get_connection

        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT consent_ref FROM revoked_consent_refs WHERE consent_ref = ?",
                ("pol_check_db",),
            ).fetchone()
            assert row is not None
        finally:
            conn.close()


class TestBrokeredAccountModel:
    """Test that AC-created accounts are properly typed as brokered."""

    def test_brokered_account_has_correct_type(self, service_client):
        """Accounts created via AC integration should be ac_brokered."""
        resp = service_client.post(
            "/integration/account-create",
            json={
                "standard_version": "1.0",
                "ac_human_id_hash": "c" * 64,
                "consent_ref": "pol_type_test",
            },
        )
        assert resp.status_code == 200
        ns_id = resp.json()["service_account_id"]

        from human_memory.database import get_connection

        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT account_type, email FROM accounts WHERE namespace_id = ?",
                (ns_id,),
            ).fetchone()
            assert row["account_type"] == "ac_brokered"
            assert row["email"] is None
        finally:
            conn.close()

    def test_brokered_account_no_synthetic_email(self, service_client):
        """Brokered accounts should not have synthetic @ac.internal emails."""
        resp = service_client.post(
            "/integration/account-create",
            json={
                "standard_version": "1.0",
                "ac_human_id_hash": "d" * 64,
                "consent_ref": "pol_no_synth",
            },
        )
        ns_id = resp.json()["service_account_id"]

        from human_memory.database import get_connection

        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT email FROM accounts WHERE namespace_id = ?", (ns_id,)
            ).fetchone()
            assert row["email"] is None  # No synthetic email
        finally:
            conn.close()


class TestBrokeredAccountPATBlock:
    """Verify brokered accounts cannot create PATs via the dashboard."""

    def test_pat_creation_returns_403_for_brokered_account(self, service_client, client):
        """A brokered account with a session should get 403 on PAT creation."""
        # Create a brokered account via AC integration
        resp = service_client.post(
            "/integration/account-create",
            json={
                "standard_version": "1.0",
                "ac_human_id_hash": "f" * 64,
                "consent_ref": "pol_pat_block",
            },
        )
        assert resp.status_code == 200
        ns_id = resp.json()["service_account_id"]

        # Look up the account ID
        from human_memory.database import get_connection

        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT id FROM accounts WHERE namespace_id = ?", (ns_id,)
            ).fetchone()
            account_id = row["id"]
        finally:
            conn.close()

        # Create a session directly (bypassing magic link — simulates the guard gap)
        from human_memory.services.account_service import create_session
        from human_memory.utils.csrf import generate_csrf_token
        from fastapi.testclient import TestClient
        from human_memory.main import app

        session = create_session(account_id)
        dc = TestClient(app)
        dc.cookies.set("hm_session", session["session_id"])
        csrf = generate_csrf_token(session["session_id"])

        # Attempt PAT creation — should be blocked
        resp = dc.post(
            "/api/tokens",
            json={"name": "should-fail", "scopes": ["memory:store"], "expires_in_days": 30},
            headers={"X-CSRF-Token": csrf},
        )
        assert resp.status_code == 403
        assert "brokered" in resp.json()["detail"].lower()


class TestBrokeredAccountSessionGuard:
    """Verify brokered accounts cannot get dashboard sessions via magic link."""

    def test_verify_magic_link_rejects_brokered_account(self, service_client, client):
        """A brokered account that somehow reaches verify_magic_link gets 403."""
        # Create a brokered account via AC integration
        resp = service_client.post(
            "/integration/account-create",
            json={
                "standard_version": "1.0",
                "ac_human_id_hash": "e" * 64,
                "consent_ref": "pol_guard_test",
            },
        )
        assert resp.status_code == 200
        ns_id = resp.json()["service_account_id"]

        # Now manually set an email on this brokered account to simulate
        # a scenario where the guard is the only defense
        from human_memory.database import get_connection

        conn = get_connection()
        try:
            conn.execute(
                "UPDATE accounts SET email = ? WHERE namespace_id = ?",
                ("brokered@test.com", ns_id),
            )
            conn.commit()
        finally:
            conn.close()

        # Generate a magic link token for that email
        from human_memory.services.account_service import generate_magic_link_token

        token = generate_magic_link_token("brokered@test.com")

        # Attempt to verify — should be blocked
        resp = client.get(f"/auth/verify?token={token}", follow_redirects=False)
        assert resp.status_code == 403


class TestServiceAuth:
    def test_rejects_missing_auth(self, client, monkeypatch):
        import human_memory.middleware.service_auth as sa_mod
        from human_memory.config import Settings

        monkeypatch.setenv("AC_SERVICE_KEY", AC_SERVICE_KEY)
        new_settings = Settings()
        monkeypatch.setattr("human_memory.config.settings", new_settings)
        monkeypatch.setattr(sa_mod, "settings", new_settings)

        resp = client.post(
            "/integration/account-check",
            json={
                "standard_version": "1.0",
                "ac_human_id_hash": TEST_HASH,
                "consent_ref": "pol_test",
            },
        )
        assert resp.status_code == 401

    def test_rejects_invalid_key(self, client, monkeypatch):
        import human_memory.middleware.service_auth as sa_mod
        from human_memory.config import Settings

        monkeypatch.setenv("AC_SERVICE_KEY", AC_SERVICE_KEY)
        new_settings = Settings()
        monkeypatch.setattr("human_memory.config.settings", new_settings)
        monkeypatch.setattr(sa_mod, "settings", new_settings)

        client.headers["Authorization"] = "Bearer wrong-key"
        resp = client.post(
            "/integration/account-check",
            json={
                "standard_version": "1.0",
                "ac_human_id_hash": TEST_HASH,
                "consent_ref": "pol_test",
            },
        )
        assert resp.status_code == 401

    def test_rejects_when_not_configured(self, client):
        """AC_SERVICE_KEY defaults to empty — requests should be rejected."""
        client.headers["Authorization"] = f"Bearer {AC_SERVICE_KEY}"
        resp = client.post(
            "/integration/account-check",
            json={
                "standard_version": "1.0",
                "ac_human_id_hash": TEST_HASH,
                "consent_ref": "pol_test",
            },
        )
        assert resp.status_code == 401
