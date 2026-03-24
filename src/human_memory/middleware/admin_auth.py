"""Admin API key authentication dependency."""

import secrets

from fastapi import HTTPException, Request

from human_memory.config import settings


async def require_admin_key(request: Request) -> None:
    """FastAPI dependency: require valid X-Admin-Key header.

    Returns 401 for any auth failure (missing key, wrong key, or not configured).
    Uses the same error response regardless of failure reason to avoid leaking config state.
    """
    provided_key = request.headers.get("X-Admin-Key", "")
    valid = bool(
        settings.ADMIN_API_KEY
        and provided_key
        and secrets.compare_digest(provided_key, settings.ADMIN_API_KEY)
    )
    if not valid:
        raise HTTPException(
            status_code=401,
            detail={"error": "unauthorized", "detail": "Invalid or missing admin API key"},
        )
