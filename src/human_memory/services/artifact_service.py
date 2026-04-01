"""AC per-request artifact JWT validation.

Implements all MUST checks from Artifact 1 §6.1:
1. JWT signature (RS256 via JWKS)
2. iss == "agentcafe"
3. aud == "human-memory"
4. exp not expired
5. iat not in future (5s tolerance)
6. standard_version == "1.0"
7. action matches allowed set
8. request_hash matches SHA-256(METHOD\n + path\n + body)
9. consent_ref not revoked
10. sub matches ac_namespace_bindings[ac_human_id_hash]
11. jti replay detection (MUST for mutating, implemented for all)
"""

import hashlib
import hmac
import time

import jwt as pyjwt
import structlog
from fastapi import HTTPException

from human_memory.database import get_connection
from human_memory.middleware.replay_guard import replay_guard
from human_memory.models.auth import ArtifactClaims
from human_memory.services.jwks_service import jwks_fetcher

log = structlog.get_logger()

# Valid action IDs for Human Memory (from AC answers doc).
_VALID_ACTIONS = frozenset({"store", "retrieve", "list", "search", "briefing"})

# Actions that mutate state — jti replay detection is MUST per §9.1.
_MUTATING_ACTIONS = frozenset({"store"})


def _artifact_error(status: int, error: str, message: str, jti: str | None = None) -> HTTPException:
    """Build an artifact validation error per Artifact 1 §8."""
    detail: dict = {"error": error, "message": message}
    if jti:
        detail["jti"] = jti
    return HTTPException(status_code=status, detail=detail)


def validate_artifact(
    token_str: str,
    request_method: str,
    request_path: str,
    request_body_bytes: bytes,
) -> ArtifactClaims:
    """Validate an AC artifact JWT and return parsed claims.

    Implements the full validation sequence from Artifact 1 §6.1.
    Raises HTTPException on any validation failure.
    """
    # 1. Decode header (unverified) to get kid
    try:
        unverified_header = pyjwt.get_unverified_header(token_str)
    except pyjwt.exceptions.DecodeError:
        raise _artifact_error(401, "artifact_invalid", "Malformed artifact JWT") from None

    kid = unverified_header.get("kid")
    if not kid:
        raise _artifact_error(401, "artifact_invalid", "Artifact missing kid header")

    # 2. Get public key from JWKS
    public_key = jwks_fetcher.get_key(kid)
    if public_key is None:
        raise _artifact_error(401, "artifact_invalid", f"Unknown signing key: {kid}")

    # 3. Decode and verify signature, audience, issuer, expiry
    try:
        payload = pyjwt.decode(
            token_str,
            public_key,
            algorithms=["RS256"],
            audience="human-memory",
            issuer="agentcafe",
            options={
                "require": [
                    "iss",
                    "aud",
                    "sub",
                    "exp",
                    "iat",
                    "jti",
                    "action",
                    "scopes",
                    "consent_ref",
                    "ac_human_id_hash",
                    "identity_binding",
                    "request_hash",
                    "standard_version",
                ],
            },
            leeway=5,
        )
    except pyjwt.ExpiredSignatureError:
        raise _artifact_error(401, "artifact_expired", "Artifact has expired") from None
    except pyjwt.InvalidAudienceError:
        raise _artifact_error(
            403, "artifact_audience_mismatch", "Artifact audience does not match this service"
        ) from None
    except pyjwt.InvalidIssuerError:
        raise _artifact_error(
            403, "artifact_issuer_mismatch", "Artifact issuer is not agentcafe"
        ) from None
    except pyjwt.InvalidSignatureError:
        raise _artifact_error(
            401, "artifact_invalid", "Artifact signature verification failed"
        ) from None
    except pyjwt.MissingRequiredClaimError as e:
        raise _artifact_error(401, "artifact_invalid", f"Missing required claim: {e}") from None
    except pyjwt.PyJWTError:
        raise _artifact_error(401, "artifact_invalid", "Artifact validation failed") from None

    jti = payload.get("jti")

    # 4. standard_version check
    if payload.get("standard_version") != "1.0":
        raise _artifact_error(
            422,
            "artifact_version_unsupported",
            f"Unsupported standard version: {payload.get('standard_version')}. Supported: 1.0",
            jti=jti,
        )

    # 5. iat not in future (5s tolerance)
    now = time.time()
    iat = payload.get("iat", 0)
    if iat > now + 5:
        raise _artifact_error(401, "artifact_invalid", "Artifact iat is in the future", jti=jti)

    # 6. action is valid for this service
    action = payload.get("action")
    if action not in _VALID_ACTIONS:
        raise _artifact_error(
            403,
            "artifact_audience_mismatch",
            f"Invalid action for this service: {action}",
            jti=jti,
        )

    # 7. request_hash: SHA-256(METHOD\n + normalized_path\n + body_bytes)
    method = request_method.upper()
    normalized_path = request_path.rstrip("/")
    hash_input = f"{method}\n{normalized_path}\n".encode("utf-8") + request_body_bytes
    expected_hash = hashlib.sha256(hash_input).hexdigest()
    claimed_hash = payload.get("request_hash", "")
    if not hmac.compare_digest(expected_hash, claimed_hash):
        raise _artifact_error(
            400, "request_hash_mismatch", "Request body hash does not match artifact", jti=jti
        )

    # 8. consent_ref not revoked
    consent_ref = payload.get("consent_ref", "")
    conn = get_connection()
    try:
        revoked = conn.execute(
            "SELECT 1 FROM revoked_consent_refs WHERE consent_ref = ?",
            (consent_ref,),
        ).fetchone()
    finally:
        conn.close()
    if revoked:
        raise _artifact_error(
            403,
            "consent_revoked",
            f"Consent reference has been revoked: {consent_ref}",
            jti=jti,
        )

    # 9. sub matches binding for ac_human_id_hash
    ac_hash = payload.get("ac_human_id_hash", "")
    sub = payload.get("sub", "")
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT namespace_id FROM ac_namespace_bindings WHERE ac_human_id_hash = ?",
            (ac_hash,),
        ).fetchone()
    finally:
        conn.close()
    if not row:
        raise _artifact_error(
            403, "artifact_subject_unknown", "No account binding found for this identity", jti=jti
        )
    if row["namespace_id"] != sub:
        raise _artifact_error(
            403,
            "artifact_subject_unknown",
            "Artifact subject does not match account binding",
            jti=jti,
        )

    # 10. jti replay detection (MUST for mutating, implemented for all per SHOULD)
    if not replay_guard.check_and_record(jti):
        raise _artifact_error(
            409, "artifact_replay_detected", "Artifact has already been used", jti=jti
        )

    log.info(
        "artifact_validated",
        jti=jti,
        action=action,
        sub=sub,
        consent_ref=consent_ref,
    )

    return ArtifactClaims(
        iss=payload["iss"],
        aud=payload["aud"],
        sub=payload["sub"],
        exp=payload["exp"],
        iat=payload["iat"],
        jti=payload["jti"],
        action=payload["action"],
        scopes=payload["scopes"],
        consent_ref=payload["consent_ref"],
        ac_human_id_hash=payload["ac_human_id_hash"],
        identity_binding=payload["identity_binding"],
        request_hash=payload["request_hash"],
        standard_version=payload["standard_version"],
    )
