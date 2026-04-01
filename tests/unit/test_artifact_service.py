"""Tests for AC artifact JWT validation (one test per MUST check from Artifact 1 §6.1)."""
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
from human_memory.services.artifact_service import validate_artifact
from human_memory.services.jwks_service import jwks_fetcher


# --- Test key infrastructure ---


@pytest.fixture
def art_keys():
    """Generate an RS256 key pair for artifact signing."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()
    kid = "art_test001"
    # Inject into JWKS fetcher so validation can find it
    jwks_fetcher._inject_key(kid, public_key)  # pylint: disable=protected-access
    yield private_key, public_key, kid
    jwks_fetcher._clear()  # pylint: disable=protected-access


@pytest.fixture(autouse=True)
def clear_replay_guard():
    """Reset replay guard between tests."""
    yield
    replay_guard._clear()  # pylint: disable=protected-access


@pytest.fixture
def ac_binding():
    """Create an ac_namespace_bindings row and return (hash, namespace_id)."""
    ac_hash = "a" * 64
    namespace_id = "ns_arttest001"
    conn = get_connection()
    try:
        # Ensure namespace_status exists (required by some service paths, harmless if not)
        conn.execute(
            "INSERT OR IGNORE INTO namespace_status (namespace_id) VALUES (?)",
            (namespace_id,),
        )
        conn.execute(
            "INSERT OR IGNORE INTO ac_namespace_bindings (ac_human_id_hash, namespace_id) VALUES (?, ?)",
            (ac_hash, namespace_id),
        )
        conn.commit()
    finally:
        conn.close()
    return ac_hash, namespace_id


def _make_request_hash(method: str, path: str, body_bytes: bytes) -> str:
    """Compute request_hash the same way AC does."""
    normalized_path = path.rstrip("/")
    hash_input = f"{method.upper()}\n{normalized_path}\n".encode("utf-8") + body_bytes
    return hashlib.sha256(hash_input).hexdigest()


def _sign_artifact(
    private_key,
    kid: str,
    claims: dict,
) -> str:
    """Sign an artifact JWT with the given key and claims."""
    return pyjwt.encode(
        claims,
        private_key,
        algorithm="RS256",
        headers={"kid": kid},
    )


def _valid_claims(ac_hash: str, namespace_id: str, body_bytes: bytes, **overrides) -> dict:
    """Build a valid artifact claims dict."""
    now = int(time.time())
    claims = {
        "iss": "agentcafe",
        "aud": "human-memory",
        "sub": namespace_id,
        "iat": now,
        "exp": now + 30,
        "jti": str(uuid.uuid4()),
        "action": "store",
        "scopes": ["human-memory:store"],
        "consent_ref": "pol_test001",
        "ac_human_id_hash": ac_hash,
        "identity_binding": "broker_delegated",
        "request_hash": _make_request_hash("POST", "/memory/store", body_bytes),
        "standard_version": "1.0",
    }
    claims.update(overrides)
    return claims


BODY_BYTES = json.dumps(
    {"key": "test/doc", "value": {"hello": "world"}}, sort_keys=True, separators=(",", ":")
).encode("utf-8")


class TestValidArtifact:
    def test_valid_artifact_passes(self, art_keys, ac_binding):
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding
        claims = _valid_claims(ac_hash, ns_id, BODY_BYTES)
        token = _sign_artifact(private_key, kid, claims)

        result = validate_artifact(token, "POST", "/memory/store", BODY_BYTES)
        assert result.iss == "agentcafe"
        assert result.aud == "human-memory"
        assert result.sub == ns_id
        assert result.action == "store"
        assert result.jti == claims["jti"]


class TestSignatureValidation:
    def test_malformed_jwt_rejected(self, art_keys, ac_binding):  # pylint: disable=unused-argument
        with pytest.raises(Exception) as exc_info:
            validate_artifact("not-a-jwt", "POST", "/memory/store", BODY_BYTES)
        assert exc_info.value.status_code == 401
        assert exc_info.value.detail["error"] == "artifact_invalid"

    def test_wrong_signature_rejected(self, art_keys, ac_binding):
        """Sign with a different key than what's in JWKS."""
        _, _, kid = art_keys
        ac_hash, ns_id = ac_binding
        wrong_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        claims = _valid_claims(ac_hash, ns_id, BODY_BYTES)
        token = _sign_artifact(wrong_key, kid, claims)

        with pytest.raises(Exception) as exc_info:
            validate_artifact(token, "POST", "/memory/store", BODY_BYTES)
        assert exc_info.value.status_code == 401
        assert exc_info.value.detail["error"] == "artifact_invalid"

    def test_unknown_kid_rejected(self, art_keys, ac_binding):
        private_key, _, _ = art_keys
        ac_hash, ns_id = ac_binding
        claims = _valid_claims(ac_hash, ns_id, BODY_BYTES)
        # Sign with a kid that's not in the JWKS cache
        token = _sign_artifact(private_key, "art_unknown", claims)

        with pytest.raises(Exception) as exc_info:
            validate_artifact(token, "POST", "/memory/store", BODY_BYTES)
        assert exc_info.value.status_code == 401
        assert exc_info.value.detail["error"] == "artifact_invalid"


class TestIssuerAndAudience:
    def test_wrong_issuer_rejected(self, art_keys, ac_binding):
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding
        claims = _valid_claims(ac_hash, ns_id, BODY_BYTES, iss="evil-issuer")
        token = _sign_artifact(private_key, kid, claims)

        with pytest.raises(Exception) as exc_info:
            validate_artifact(token, "POST", "/memory/store", BODY_BYTES)
        assert exc_info.value.status_code == 403
        assert exc_info.value.detail["error"] == "artifact_issuer_mismatch"

    def test_wrong_audience_rejected(self, art_keys, ac_binding):
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding
        claims = _valid_claims(ac_hash, ns_id, BODY_BYTES, aud="other-service")
        token = _sign_artifact(private_key, kid, claims)

        with pytest.raises(Exception) as exc_info:
            validate_artifact(token, "POST", "/memory/store", BODY_BYTES)
        assert exc_info.value.status_code == 403
        assert exc_info.value.detail["error"] == "artifact_audience_mismatch"


class TestExpiry:
    def test_expired_artifact_rejected(self, art_keys, ac_binding):
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding
        now = int(time.time())
        claims = _valid_claims(ac_hash, ns_id, BODY_BYTES, iat=now - 60, exp=now - 30)
        token = _sign_artifact(private_key, kid, claims)

        with pytest.raises(Exception) as exc_info:
            validate_artifact(token, "POST", "/memory/store", BODY_BYTES)
        assert exc_info.value.status_code == 401
        assert exc_info.value.detail["error"] == "artifact_expired"

    def test_future_iat_rejected(self, art_keys, ac_binding):
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding
        future = int(time.time()) + 300  # 5 minutes in future
        claims = _valid_claims(ac_hash, ns_id, BODY_BYTES, iat=future, exp=future + 30)
        token = _sign_artifact(private_key, kid, claims)

        with pytest.raises(Exception) as exc_info:
            validate_artifact(token, "POST", "/memory/store", BODY_BYTES)
        assert exc_info.value.status_code == 401
        assert exc_info.value.detail["error"] == "artifact_invalid"


class TestStandardVersion:
    def test_unsupported_version_rejected(self, art_keys, ac_binding):
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding
        claims = _valid_claims(ac_hash, ns_id, BODY_BYTES, standard_version="2.0")
        token = _sign_artifact(private_key, kid, claims)

        with pytest.raises(Exception) as exc_info:
            validate_artifact(token, "POST", "/memory/store", BODY_BYTES)
        assert exc_info.value.status_code == 422
        assert exc_info.value.detail["error"] == "artifact_version_unsupported"


class TestAction:
    def test_invalid_action_rejected(self, art_keys, ac_binding):
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding
        claims = _valid_claims(ac_hash, ns_id, BODY_BYTES, action="delete")
        token = _sign_artifact(private_key, kid, claims)

        with pytest.raises(Exception) as exc_info:
            validate_artifact(token, "POST", "/memory/store", BODY_BYTES)
        assert exc_info.value.status_code == 403
        assert exc_info.value.detail["error"] == "artifact_audience_mismatch"


class TestRequestHash:
    def test_wrong_body_rejected(self, art_keys, ac_binding):
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding
        claims = _valid_claims(ac_hash, ns_id, BODY_BYTES)
        token = _sign_artifact(private_key, kid, claims)

        different_body = b'{"key":"different"}'
        with pytest.raises(Exception) as exc_info:
            validate_artifact(token, "POST", "/memory/store", different_body)
        assert exc_info.value.status_code == 400
        assert exc_info.value.detail["error"] == "request_hash_mismatch"

    def test_wrong_method_rejected(self, art_keys, ac_binding):
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding
        claims = _valid_claims(ac_hash, ns_id, BODY_BYTES)
        token = _sign_artifact(private_key, kid, claims)

        with pytest.raises(Exception) as exc_info:
            validate_artifact(token, "GET", "/memory/store", BODY_BYTES)
        assert exc_info.value.status_code == 400
        assert exc_info.value.detail["error"] == "request_hash_mismatch"

    def test_wrong_path_rejected(self, art_keys, ac_binding):
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding
        claims = _valid_claims(ac_hash, ns_id, BODY_BYTES)
        token = _sign_artifact(private_key, kid, claims)

        with pytest.raises(Exception) as exc_info:
            validate_artifact(token, "POST", "/memory/retrieve", BODY_BYTES)
        assert exc_info.value.status_code == 400
        assert exc_info.value.detail["error"] == "request_hash_mismatch"

    def test_trailing_slash_normalized(self, art_keys, ac_binding):
        """Path with trailing slash should match path without."""
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding
        # Hash computed without trailing slash
        claims = _valid_claims(ac_hash, ns_id, BODY_BYTES)
        token = _sign_artifact(private_key, kid, claims)

        # Pass path WITH trailing slash — should still validate
        result = validate_artifact(token, "POST", "/memory/store/", BODY_BYTES)
        assert result.action == "store"


class TestConsentRevocation:
    def test_revoked_consent_ref_rejected(self, art_keys, ac_binding):
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding

        # Revoke the consent ref first
        conn = get_connection()
        try:
            conn.execute(
                "INSERT INTO revoked_consent_refs (consent_ref) VALUES (?)",
                ("pol_test001",),
            )
            conn.commit()
        finally:
            conn.close()

        claims = _valid_claims(ac_hash, ns_id, BODY_BYTES, consent_ref="pol_test001")
        token = _sign_artifact(private_key, kid, claims)

        with pytest.raises(Exception) as exc_info:
            validate_artifact(token, "POST", "/memory/store", BODY_BYTES)
        assert exc_info.value.status_code == 403
        assert exc_info.value.detail["error"] == "consent_revoked"


class TestSubjectBinding:
    def test_unknown_hash_rejected(self, art_keys, ac_binding):
        private_key, _, kid = art_keys
        _, ns_id = ac_binding
        # Use a hash that has no binding
        unknown_hash = "b" * 64
        claims = _valid_claims(unknown_hash, ns_id, BODY_BYTES, ac_human_id_hash=unknown_hash)
        token = _sign_artifact(private_key, kid, claims)

        with pytest.raises(Exception) as exc_info:
            validate_artifact(token, "POST", "/memory/store", BODY_BYTES)
        assert exc_info.value.status_code == 403
        assert exc_info.value.detail["error"] == "artifact_subject_unknown"

    def test_mismatched_sub_rejected(self, art_keys, ac_binding):
        """Hash exists but sub doesn't match the bound namespace."""
        private_key, _, kid = art_keys
        ac_hash, _ = ac_binding
        wrong_ns = "ns_wrongnamespace"
        claims = _valid_claims(ac_hash, wrong_ns, BODY_BYTES, sub=wrong_ns)
        token = _sign_artifact(private_key, kid, claims)

        with pytest.raises(Exception) as exc_info:
            validate_artifact(token, "POST", "/memory/store", BODY_BYTES)
        assert exc_info.value.status_code == 403
        assert exc_info.value.detail["error"] == "artifact_subject_unknown"


class TestReplayDetection:
    def test_replay_detected(self, art_keys, ac_binding):
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding
        fixed_jti = str(uuid.uuid4())
        claims = _valid_claims(ac_hash, ns_id, BODY_BYTES, jti=fixed_jti)
        token = _sign_artifact(private_key, kid, claims)

        # First call should succeed
        result = validate_artifact(token, "POST", "/memory/store", BODY_BYTES)
        assert result.jti == fixed_jti

        # Second call with same jti should fail
        with pytest.raises(Exception) as exc_info:
            validate_artifact(token, "POST", "/memory/store", BODY_BYTES)
        assert exc_info.value.status_code == 409
        assert exc_info.value.detail["error"] == "artifact_replay_detected"


class TestErrorFormat:
    def test_error_includes_jti_when_available(self, art_keys, ac_binding):
        """Error responses include the jti field per Artifact 1 §8."""
        private_key, _, kid = art_keys
        ac_hash, ns_id = ac_binding
        claims = _valid_claims(ac_hash, ns_id, BODY_BYTES, standard_version="99.0")
        token = _sign_artifact(private_key, kid, claims)

        with pytest.raises(Exception) as exc_info:
            validate_artifact(token, "POST", "/memory/store", BODY_BYTES)
        detail = exc_info.value.detail
        assert "jti" in detail
        assert detail["jti"] == claims["jti"]
        assert "error" in detail
        assert "message" in detail
