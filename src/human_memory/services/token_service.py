"""Personal Access Token creation, validation, and revocation (Step 3)."""

import json
import re
import threading
import uuid
from datetime import datetime, timedelta, timezone

import jwt

from human_memory.config import settings
from human_memory.database import get_connection
from human_memory.models.auth import TokenClaims
from human_memory.utils.crypto import load_private_key, load_public_key

VALID_SCOPES = {"memory:store", "memory:retrieve", "memory:list", "memory:search"}
_PREFIX_PATTERN = re.compile(r"^[a-z0-9][a-z0-9/_-]*/$")

_key_cache: dict[str, object] = {"private": None, "public": None}

# Batched last_used_at writes — flushed periodically by background task
_last_used_lock = threading.Lock()
_last_used_buffer: dict[str, str] = {}  # jti -> ISO timestamp


def _get_private_key():
    if _key_cache["private"] is None:
        _key_cache["private"] = load_private_key(settings.JWT_PRIVATE_KEY_PATH)
    return _key_cache["private"]


def _get_public_key():
    if _key_cache["public"] is None:
        _key_cache["public"] = load_public_key(settings.JWT_PUBLIC_KEY_PATH)
    return _key_cache["public"]


def _validate_prefixes(prefixes: list[str] | None) -> None:
    """Validate prefix restrictions for a PAT."""
    if prefixes is None:
        return
    if not prefixes:
        raise ValueError("prefixes must be None (no restriction) or a non-empty list")
    if len(prefixes) > 20:
        raise ValueError("Maximum 20 prefix restrictions per token")
    for p in prefixes:
        if not p.endswith("/"):
            raise ValueError(f"Each prefix must end with '/': got '{p}'")
        if len(p) < 2:
            raise ValueError(f"Prefix too short: '{p}'")
        if len(p) > 64:
            raise ValueError(f"Prefix too long: '{p}' (max 64 chars)")
        if not _PREFIX_PATTERN.match(p):
            raise ValueError(f"Invalid prefix format: '{p}'")


def create_pat(
    account_id: str,
    namespace_id: str,
    scopes: list[str],
    name: str,
    expires_in_days: int = 90,
    prefixes: list[str] | None = None,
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

    # Validate prefixes
    _validate_prefixes(prefixes)

    # Validate TTL
    if expires_in_days < 1 or expires_in_days > settings.PAT_MAX_TTL_DAYS:
        raise ValueError(f"expires_in_days must be between 1 and {settings.PAT_MAX_TTL_DAYS}")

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
    if prefixes is not None:
        claims["prefixes"] = sorted(prefixes)

    token_str = jwt.encode(claims, _get_private_key(), algorithm="RS256", headers={"kid": "hmk-1"})

    expires_at_iso = exp.strftime("%Y-%m-%dT%H:%M:%SZ")

    prefixes_json_str = json.dumps(sorted(prefixes)) if prefixes else None

    # Store PAT metadata (never the token value)
    conn = get_connection()
    try:
        conn.execute(
            """INSERT INTO personal_access_tokens
               (jti, account_id, name, scopes_json, prefixes_json, expires_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (jti, account_id, name, json.dumps(sorted(scopes)), prefixes_json_str, expires_at_iso),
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
    payload = jwt.decode(
        token_str,
        _get_public_key(),
        algorithms=["RS256"],
        issuer="human-memory",
        options={"require": ["exp", "iat", "jti", "sub", "iss", "scopes"]},
    )

    jti = payload["jti"]

    # Check revocation
    conn = get_connection()
    try:
        row = conn.execute("SELECT 1 FROM revoked_tokens WHERE jti = ?", (jti,)).fetchone()
        if row:
            raise jwt.InvalidTokenError("Token has been revoked")
    finally:
        conn.close()

    # Buffer last_used_at update (flushed periodically by background task)
    _buffer_last_used(jti)

    return TokenClaims(
        iss=payload["iss"],
        sub=payload["sub"],
        scopes=payload["scopes"],
        exp=payload["exp"],
        iat=payload["iat"],
        jti=payload["jti"],
        prefixes=payload.get("prefixes"),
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
        cursor = conn.execute("DELETE FROM revoked_tokens WHERE expires_at < ?", (now,))
        conn.commit()
        return cursor.rowcount
    finally:
        conn.close()


def list_pats_for_account(account_id: str) -> list[dict]:
    """List all active PATs for an account, including usage counts."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """SELECT p.jti, p.name, p.scopes_json, p.prefixes_json,
                      p.created_at, p.expires_at, p.last_used_at,
                      COALESCE(a.usage_count, 0) AS usage_count
               FROM personal_access_tokens p
               LEFT JOIN (
                   SELECT token_jti, COUNT(*) AS usage_count
                   FROM audit_log
                   WHERE token_jti IS NOT NULL
                   GROUP BY token_jti
               ) a ON p.jti = a.token_jti
               WHERE p.account_id = ?
               ORDER BY p.created_at DESC""",
            (account_id,),
        ).fetchall()
        return [
            {
                "jti": row["jti"],
                "name": row["name"],
                "scopes": json.loads(row["scopes_json"]),
                "prefixes": json.loads(row["prefixes_json"]) if row["prefixes_json"] else None,
                "created_at": row["created_at"],
                "expires_at": row["expires_at"],
                "last_used_at": row["last_used_at"],
                "usage_count": row["usage_count"],
            }
            for row in rows
        ]
    finally:
        conn.close()


def _buffer_last_used(jti: str) -> None:
    """Buffer a last_used_at update for batch write."""
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with _last_used_lock:
        _last_used_buffer[jti] = now_iso


def flush_last_used() -> int:
    """Flush buffered last_used_at updates to DB. Returns count flushed."""
    with _last_used_lock:
        if not _last_used_buffer:
            return 0
        batch = dict(_last_used_buffer)
        _last_used_buffer.clear()

    conn = get_connection()
    try:
        for jti, timestamp in batch.items():
            conn.execute(
                "UPDATE personal_access_tokens SET last_used_at = ? WHERE jti = ?",
                (timestamp, jti),
            )
        conn.commit()
        return len(batch)
    finally:
        conn.close()
