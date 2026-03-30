"""CSRF protection using signed double-submit pattern.

Generates HMAC-SHA256(session_id, SECRET_KEY) tokens. Deterministic per session,
no extra DB state needed.
"""

import hashlib
import hmac

from fastapi import Cookie, HTTPException, Request

from human_memory.config import settings


def generate_csrf_token(session_id: str) -> str:
    """Generate a CSRF token for a session."""
    return hmac.new(
        settings.SECRET_KEY.encode(),
        session_id.encode(),
        hashlib.sha256,
    ).hexdigest()


def validate_csrf_token(session_id: str, token: str) -> bool:
    """Validate a CSRF token against the expected value. Timing-safe comparison."""
    expected = generate_csrf_token(session_id)
    return hmac.compare_digest(expected, token)


async def verify_csrf(
    request: Request,
    session_id: str | None = Cookie(None, alias="hm_session"),
):
    """FastAPI dependency: verify CSRF token on POST requests (header or form field)."""
    if not session_id:
        raise HTTPException(status_code=403, detail="No session")
    token = request.headers.get("X-CSRF-Token", "")
    if not token:
        content_type = request.headers.get("content-type", "")
        if "form" in content_type:
            form = await request.form()
            token = form.get("_csrf_token", "")
    if not validate_csrf_token(session_id, token):
        raise HTTPException(status_code=403, detail="CSRF validation failed")
