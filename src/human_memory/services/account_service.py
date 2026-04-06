"""Account creation, magic link authentication, and session management (Step 8)."""

import uuid
from datetime import datetime, timedelta, timezone

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from human_memory.config import settings
from human_memory.database import get_connection


def _get_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.SECRET_KEY)


def normalize_email(email: str) -> str:
    """Normalize email: lowercase + strip whitespace (Round 8 D6)."""
    return email.lower().strip()


def create_account(email: str | None = None, account_type: str = "direct") -> dict:
    """Create a new account with a unique namespace.

    Args:
        email: Required for 'direct' accounts, None for 'ac_brokered'.
        account_type: 'direct' (default) or 'ac_brokered'.

    Returns account dict with id, email, namespace_id, account_type, created_at.
    Raises ValueError if email already exists or if direct account has no email.
    """
    if account_type == "direct" and not email:
        raise ValueError("Email is required for direct accounts")

    if email:
        email = normalize_email(email)

    account_id = f"hm_{uuid.uuid4().hex}"
    namespace_id = f"ns_{uuid.uuid4().hex}"

    conn = get_connection()
    try:
        # Check for existing email (only if email provided)
        if email:
            existing = conn.execute("SELECT id FROM accounts WHERE email = ?", (email,)).fetchone()
            if existing:
                raise ValueError(f"Account already exists for email: {email}")

        conn.execute(
            "INSERT INTO accounts (id, email, namespace_id, account_type) VALUES (?, ?, ?, ?)",
            (account_id, email, namespace_id, account_type),
        )

        # Initialize namespace_status
        conn.execute(
            "INSERT INTO namespace_status (namespace_id) VALUES (?)",
            (namespace_id,),
        )

        conn.commit()

        return {
            "id": account_id,
            "email": email,
            "namespace_id": namespace_id,
            "account_type": account_type,
            "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
    finally:
        conn.close()


def get_account_by_email(email: str) -> dict | None:
    """Look up an account by email. Returns account dict or None."""
    email = normalize_email(email)
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT id, email, namespace_id, account_type, created_at FROM accounts WHERE email = ?",
            (email,),
        ).fetchone()
        if row is None:
            return None
        return {
            "id": row["id"],
            "email": row["email"],
            "namespace_id": row["namespace_id"],
            "account_type": row["account_type"],
            "created_at": row["created_at"],
        }
    finally:
        conn.close()


def get_account_by_id(account_id: str) -> dict | None:
    """Look up an account by ID. Returns account dict or None."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT id, email, namespace_id, account_type, created_at FROM accounts WHERE id = ?",
            (account_id,),
        ).fetchone()
        if row is None:
            return None
        return {
            "id": row["id"],
            "email": row["email"],
            "namespace_id": row["namespace_id"],
            "account_type": row["account_type"],
            "created_at": row["created_at"],
        }
    finally:
        conn.close()


def generate_magic_link_token(email: str) -> str:
    """Generate a signed, time-limited magic link token for an email."""
    email = normalize_email(email)
    serializer = _get_serializer()
    return serializer.dumps(email, salt="magic-link")


def verify_magic_link_token(token: str) -> str | None:
    """Verify a magic link token. Returns the email or None if invalid/expired."""
    serializer = _get_serializer()
    try:
        email = serializer.loads(token, salt="magic-link", max_age=settings.MAGIC_LINK_EXPIRY)
        return normalize_email(email)
    except (BadSignature, SignatureExpired):
        return None


def create_session(account_id: str) -> dict:
    """Create a new session for an account. Returns session dict."""
    session_id = f"sess_{uuid.uuid4().hex}"
    expires_at = (datetime.now(timezone.utc) + timedelta(seconds=settings.SESSION_EXPIRY)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )

    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO sessions (id, account_id, expires_at) VALUES (?, ?, ?)",
            (session_id, account_id, expires_at),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "session_id": session_id,
        "account_id": account_id,
        "expires_at": expires_at,
    }


def validate_session(session_id: str) -> dict | None:
    """Validate a session ID. Returns session dict or None if invalid/expired."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn = get_connection()
    try:
        row = conn.execute(
            """SELECT id, account_id, expires_at FROM sessions
               WHERE id = ? AND expires_at > ?""",
            (session_id, now),
        ).fetchone()
        if row is None:
            return None
        return {
            "session_id": row["id"],
            "account_id": row["account_id"],
            "expires_at": row["expires_at"],
        }
    finally:
        conn.close()


def delete_session(session_id: str) -> None:
    """Delete a session (logout)."""
    conn = get_connection()
    try:
        conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        conn.commit()
    finally:
        conn.close()


def cleanup_expired_sessions() -> int:
    """Remove expired sessions. Returns count removed."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn = get_connection()
    try:
        cursor = conn.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
        conn.commit()
        return cursor.rowcount
    finally:
        conn.close()
