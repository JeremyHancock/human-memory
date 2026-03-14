"""Personal Access Token creation, validation, and revocation (Step 3)."""

import json
import uuid
from datetime import datetime, timedelta, timezone

import jwt

from human_memory.config import settings
from human_memory.database import get_connection
from human_memory.models.auth import TokenClaims
from human_memory.utils.crypto import load_private_key, load_public_key

VALID_SCOPES = {"memory:store", "memory:retrieve", "memory:list"}

_private_key = None
_public_key = None


def _get_private_key():
    global _private_key
    if _private_key is None:
        _private_key = load_private_key(settings.JWT_PRIVATE_KEY_PATH)
    return _private_key


def _get_public_key():
    global _public_key
    if _public_key is None:
        _public_key = load_public_key(settings.JWT_PUBLIC_KEY_PATH)
    return _public_key


def create_pat(
    account_id: str,
    namespace_id: str,
    scopes: list[str],
    name: str,
    expires_in_days: int = 90,
) -> tuple[str, str, str]:
    """Create a Personal Access Token.

    Returns (jwt_string, jti, expires_at_iso).
    The JWT string is displayed once and never stored.
    """
    # Validate scopes
    invalid = set(scopes) - VALID_SCOPES
    if invalid:
        raise ValueError(f"Invalid scopes: {invalid}. Valid: {VALID_SCOPES}")
    if not scopes:
        raise ValueError("At least one scope is required")

    # Validate TTL
    if expires_in_days < 1 or expires_in_days > settings.PAT_MAX_TTL_DAYS:
        raise ValueError(
            f"expires_in_days must be between 1 and {settings.PAT_MAX_TTL_DAYS}"
        )

    now = datetime.now(timezone.utc)
    exp = now + timedelta(days=expires_in_days)
    jti = f"pat_{uuid.uuid4().hex[:16]}"

    claims = {
        "iss": "human-memory",
        "sub": namespace_id,
        "scopes": sorted(scopes),
        "exp": int(exp.timestamp()),
        "iat": int(now.timestamp()),
        "jti": jti,
    }

    token_str = jwt.encode(claims, _get_private_key(), algorithm="RS256")

    expires_at_iso = exp.strftime("%Y-%m-%dT%H:%M:%SZ")

    # Store PAT metadata (never the token value)
    conn = get_connection()
    try:
        conn.execute(
            """INSERT INTO personal_access_tokens
               (jti, account_id, name, scopes_json, expires_at)
               VALUES (?, ?, ?, ?, ?)""",
            (jti, account_id, name, json.dumps(sorted(scopes)), expires_at_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return token_str, jti, expires_at_iso


def validate_token(token_str: str) -> TokenClaims:
    """Validate a Bearer token (PAT).

    Returns TokenClaims on success.
    Raises jwt.InvalidTokenError or ValueError on failure.
    """
    try:
        payload = jwt.decode(
            token_str,
            _get_public_key(),
            algorithms=["RS256"],
            issuer="human-memory",
            options={"require": ["exp", "iat", "jti", "sub", "iss", "scopes"]},
        )
    except jwt.ExpiredSignatureError:
        raise
    except jwt.InvalidTokenError:
        raise

    jti = payload["jti"]

    # Check revocation
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT 1 FROM revoked_tokens WHERE jti = ?", (jti,)
        ).fetchone()
        if row:
            raise jwt.InvalidTokenError("Token has been revoked")
    finally:
        conn.close()

    # Update last_used_at for PATs
    conn = get_connection()
    try:
        conn.execute(
            """UPDATE personal_access_tokens
               SET last_used_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
               WHERE jti = ?""",
            (jti,),
        )
        conn.commit()
    finally:
        conn.close()

    return TokenClaims(
        iss=payload["iss"],
        sub=payload["sub"],
        scopes=payload["scopes"],
        exp=payload["exp"],
        iat=payload["iat"],
        jti=payload["jti"],
    )


def revoke_token(jti: str, expires_at: str) -> None:
    """Revoke a token by adding its jti to the revocation list."""
    conn = get_connection()
    try:
        conn.execute(
            "INSERT OR IGNORE INTO revoked_tokens (jti, expires_at) VALUES (?, ?)",
            (jti, expires_at),
        )
        # Also remove from active PAT list
        conn.execute("DELETE FROM personal_access_tokens WHERE jti = ?", (jti,))
        conn.commit()
    finally:
        conn.close()


def prune_expired_revocations() -> int:
    """Remove revoked token entries that have passed their expiry. Returns count pruned."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn = get_connection()
    try:
        cursor = conn.execute(
            "DELETE FROM revoked_tokens WHERE expires_at < ?", (now,)
        )
        conn.commit()
        return cursor.rowcount
    finally:
        conn.close()


def list_pats_for_account(account_id: str) -> list[dict]:
    """List all active PATs for an account."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """SELECT jti, name, scopes_json, created_at, expires_at, last_used_at
               FROM personal_access_tokens
               WHERE account_id = ?
               ORDER BY created_at DESC""",
            (account_id,),
        ).fetchall()
        return [
            {
                "jti": row["jti"],
                "name": row["name"],
                "scopes": json.loads(row["scopes_json"]),
                "created_at": row["created_at"],
                "expires_at": row["expires_at"],
                "last_used_at": row["last_used_at"],
            }
            for row in rows
        ]
    finally:
        conn.close()
