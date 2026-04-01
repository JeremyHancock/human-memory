"""End-to-end tests for AC artifact auth path through memory endpoints."""
# pylint: disable=redefined-outer-name

import hashlib
import json
import time
import uuid

import jwt as pyjwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from human_memory.database import get_connection
from human_memory.middleware.replay_guard import replay_guard
from human_memory.services.jwks_service import jwks_fetcher


AC_SERVICE_KEY = "test-ac-service-key-for-ac-auth"


@pytest.fixture
def art_keys():
    """Generate RS256 key pair and inject into JWKS fetcher."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()
    kid = "art_inttest001"
    jwks_fetcher._inject_key(kid, public_key)  # pylint: disable=protected-access
    yield private_key, public_key, kid
    jwks_fetcher._clear()  # pylint: disable=protected-access


@pytest.fixture(autouse=True)
def clear_replay():
    yield
    replay_guard._clear()  # pylint: disable=protected-access


@pytest.fixture
def ac_env(monkeypatch):
    """Configure AC_SERVICE_KEY in settings."""
    from human_memory.config import Settings

    monkeypatch.setenv("AC_SERVICE_KEY", AC_SERVICE_KEY)
    new_settings = Settings()
    monkeypatch.setattr("human_memory.config.settings", new_settings)

    import human_memory.middleware.auth_middleware as auth_mw

    monkeypatch.setattr(auth_mw, "settings", new_settings)

    import human_memory.middleware.service_auth as sa_mod

    monkeypatch.setattr(sa_mod, "settings", new_settings)

    return AC_SERVICE_KEY


@pytest.fixture
def ac_binding(ac_env):  # pylint: disable=unused-argument
    """Create an AC-brokered account via integration endpoint, return (hash, namespace_id)."""
    ac_hash = "c" * 64
    from human_memory.services import account_service

    account = account_service.create_account(f"ac_{ac_hash[:16]}@ac.internal")
    namespace_id = account["namespace_id"]

    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO ac_namespace_bindings (ac_human_id_hash, namespace_id) VALUES (?, ?)",
            (ac_hash, namespace_id),
        )
        conn.commit()
    finally:
        conn.close()
    return ac_hash, namespace_id


def _make_request_hash(method: str, path: str, body_bytes: bytes) -> str:
    normalized_path = path.rstrip("/")
    hash_input = f"{method.upper()}\n{normalized_path}\n".encode("utf-8") + body_bytes
    return hashlib.sha256(hash_input).hexdigest()


def _make_artifact(
    private_key, kid, ac_hash, namespace_id, action, method, path, body_bytes, **overrides
):
    """Build and sign an artifact JWT."""
    now = int(time.time())
    claims = {
        "iss": "agentcafe",
        "aud": "human-memory",
        "sub": namespace_id,
        "iat": now,
        "exp": now + 30,
        "jti": str(uuid.uuid4()),
        "action": action,
        "scopes": [f"human-memory:{action}"],
        "consent_ref": "pol_inttest",
        "ac_human_id_hash": ac_hash,
        "identity_binding": "broker_delegated",
        "request_hash": _make_request_hash(method, path, body_bytes),
        "standard_version": "1.0",
    }
    claims.update(overrides)
    return pyjwt.encode(claims, private_key, algorithm="RS256", headers={"kid": kid})


def _ac_request(
    client, method, path, body_dict, private_key, kid, ac_hash, namespace_id, action, **overrides
):
    """Make an artifact-authed request. Returns response."""
    body_bytes = json.dumps(body_dict, sort_keys=True, separators=(",", ":")).encode("utf-8")
    artifact = _make_artifact(
        private_key, kid, ac_hash, namespace_id, action, method, path, body_bytes, **overrides
    )
    headers = {
        "Authorization": f"Bearer {AC_SERVICE_KEY}",
        "X-AgentCafe-Authorization": f"Bearer {artifact}",
        "Content-Type": "application/json",
    }
    return client.request(method, path, content=body_bytes, headers=headers)


class TestArtifactAuthStore:
    def test_store_via_artifact(self, client, art_keys, ac_binding):
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding

        resp = _ac_request(
            client,
            "POST",
            "/memory/store",
            {"key": "test/ac/doc", "value": {"hello": "from-ac"}},
            private_key,
            kid,
            ac_hash,
            ns_id,
            "store",
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["key"] == "test/ac/doc"
        assert data["revision"] == 1

    def test_retrieve_what_was_stored(self, client, art_keys, ac_binding):
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding

        # Store
        _ac_request(
            client,
            "POST",
            "/memory/store",
            {"key": "test/ac/retrieve", "value": {"data": 42}},
            private_key,
            kid,
            ac_hash,
            ns_id,
            "store",
        )

        # Retrieve
        resp = _ac_request(
            client,
            "POST",
            "/memory/retrieve",
            {"key": "test/ac/retrieve"},
            private_key,
            kid,
            ac_hash,
            ns_id,
            "retrieve",
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["found"] is True
        assert data["value"]["data"] == 42


class TestArtifactAuthList:
    def test_list_via_artifact(self, client, art_keys, ac_binding):
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding

        # Store a doc
        _ac_request(
            client,
            "POST",
            "/memory/store",
            {"key": "test/ac/listed", "value": {"x": 1}},
            private_key,
            kid,
            ac_hash,
            ns_id,
            "store",
        )

        # List
        resp = _ac_request(
            client,
            "POST",
            "/memory/list",
            {"prefix": "test/ac/"},
            private_key,
            kid,
            ac_hash,
            ns_id,
            "list",
        )
        assert resp.status_code == 200
        keys = [e["key"] for e in resp.json()["keys"]]
        assert "test/ac/listed" in keys


class TestArtifactAuthSearch:
    def test_search_via_artifact(self, client, art_keys, ac_binding):
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding

        # Store a doc with searchable content
        _ac_request(
            client,
            "POST",
            "/memory/store",
            {"key": "test/ac/searchable", "value": {"content": "quantum entanglement experiments"}},
            private_key,
            kid,
            ac_hash,
            ns_id,
            "store",
        )

        # Search
        resp = _ac_request(
            client,
            "POST",
            "/memory/search",
            {"query": "quantum entanglement"},
            private_key,
            kid,
            ac_hash,
            ns_id,
            "search",
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_results"] >= 1


class TestArtifactAuthBriefing:
    def test_briefing_via_artifact(self, client, art_keys, ac_binding):
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding

        # Store a doc
        _ac_request(
            client,
            "POST",
            "/memory/store",
            {"key": "test/ac/brief", "value": {"note": "briefing test"}},
            private_key,
            kid,
            ac_hash,
            ns_id,
            "store",
        )

        # Briefing
        resp = _ac_request(
            client,
            "POST",
            "/memory/briefing",
            {},
            private_key,
            kid,
            ac_hash,
            ns_id,
            "briefing",
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_documents"] >= 1


class TestNamespaceIsolation:
    def test_ac_user_cannot_see_pat_user_data(self, client, art_keys, ac_binding, authed_client):
        """AC-brokered user and PAT user have separate namespaces."""
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding
        pat_client, _pat_account = authed_client

        # PAT user stores a doc
        pat_client.post("/memory/store", json={"key": "test/pat/secret", "value": {"secret": True}})

        # AC user retrieves the same key — should get found: false
        resp = _ac_request(
            client,
            "POST",
            "/memory/retrieve",
            {"key": "test/pat/secret"},
            private_key,
            kid,
            ac_hash,
            ns_id,
            "retrieve",
        )
        assert resp.status_code == 200
        assert resp.json()["found"] is False

    def test_two_ac_users_isolated(self, client, art_keys, ac_env):  # pylint: disable=unused-argument
        """Two different AC-brokered users don't see each other's data."""
        private_key, _, kid = art_keys

        from human_memory.services import account_service

        # User A
        hash_a = "d" * 64
        acct_a = account_service.create_account(f"ac_{hash_a[:16]}@ac.internal")
        ns_a = acct_a["namespace_id"]
        conn = get_connection()
        try:
            conn.execute(
                "INSERT INTO ac_namespace_bindings (ac_human_id_hash, namespace_id) VALUES (?, ?)",
                (hash_a, ns_a),
            )
            conn.commit()
        finally:
            conn.close()

        # User B
        hash_b = "e" * 64
        acct_b = account_service.create_account(f"ac_{hash_b[:16]}@ac.internal")
        ns_b = acct_b["namespace_id"]
        conn = get_connection()
        try:
            conn.execute(
                "INSERT INTO ac_namespace_bindings (ac_human_id_hash, namespace_id) VALUES (?, ?)",
                (hash_b, ns_b),
            )
            conn.commit()
        finally:
            conn.close()

        # User A stores
        _ac_request(
            client,
            "POST",
            "/memory/store",
            {"key": "test/isolation", "value": {"owner": "a"}},
            private_key,
            kid,
            hash_a,
            ns_a,
            "store",
        )

        # User B retrieves — should not find it
        resp = _ac_request(
            client,
            "POST",
            "/memory/retrieve",
            {"key": "test/isolation"},
            private_key,
            kid,
            hash_b,
            ns_b,
            "retrieve",
        )
        assert resp.status_code == 200
        assert resp.json()["found"] is False


class TestPATRegression:
    def test_pat_still_works(self, authed_client):
        """PAT auth path remains fully functional."""
        client, _account = authed_client
        resp = client.post(
            "/memory/store", json={"key": "test/pat/regression", "value": {"works": True}}
        )
        assert resp.status_code == 200

        resp = client.post("/memory/retrieve", json={"key": "test/pat/regression"})
        assert resp.status_code == 200
        assert resp.json()["found"] is True
        assert resp.json()["value"]["works"] is True


class TestArtifactAuthErrors:
    def test_missing_service_credential(self, client, art_keys, ac_binding):
        """Artifact auth requires service credential in Authorization header."""
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding

        body_bytes = json.dumps({"key": "test/fail"}, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
        artifact = _make_artifact(
            private_key, kid, ac_hash, ns_id, "store", "POST", "/memory/store", body_bytes
        )

        # Only send artifact header, no Authorization
        resp = client.post(
            "/memory/store",
            content=body_bytes,
            headers={"X-AgentCafe-Authorization": f"Bearer {artifact}"},
        )
        assert resp.status_code == 401

    def test_wrong_service_credential(self, client, art_keys, ac_binding):
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding

        body_bytes = json.dumps({"key": "test/fail"}, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
        artifact = _make_artifact(
            private_key, kid, ac_hash, ns_id, "store", "POST", "/memory/store", body_bytes
        )

        resp = client.post(
            "/memory/store",
            content=body_bytes,
            headers={
                "Authorization": "Bearer wrong-key",
                "X-AgentCafe-Authorization": f"Bearer {artifact}",
            },
        )
        assert resp.status_code == 401

    def test_scope_enforcement(self, client, art_keys, ac_binding):
        """Artifact with retrieve scope cannot store."""
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding

        # Pass action=retrieve but call /memory/store endpoint
        body_dict = {"key": "test/scope", "value": {"x": 1}}
        body_bytes = json.dumps(body_dict, sort_keys=True, separators=(",", ":")).encode("utf-8")
        artifact = _make_artifact(
            private_key,
            kid,
            ac_hash,
            ns_id,
            "retrieve",  # action = retrieve
            "POST",
            "/memory/store",
            body_bytes,
        )
        headers = {
            "Authorization": f"Bearer {AC_SERVICE_KEY}",
            "X-AgentCafe-Authorization": f"Bearer {artifact}",
        }
        resp = client.post("/memory/store", content=body_bytes, headers=headers)
        # Should fail either at scope check (403) or the route itself
        assert resp.status_code == 403
