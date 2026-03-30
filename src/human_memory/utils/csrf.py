"""CSRF protection using signed double-submit pattern.

Generates HMAC-SHA256(session_id, SECRET_KEY) tokens. Deterministic per session,
no extra DB state needed.
"""

import hashlib
import hmac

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
