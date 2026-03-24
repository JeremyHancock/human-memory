"""Admin API key authentication dependency."""

import secrets

from fastapi import HTTPException, Request

from human_memory.config import settings


async def require_admin_key(request: Request) -> None:
    """FastAPI dependency: require valid X-Admin-Key header.

    Returns 401 if ADMIN_API_KEY is not configured.
    Returns 403 if the provided key doesn't match.
    """
    if not settings.ADMIN_API_KEY:
        raise HTTPException(
            status_code=401,
            detail={"error": "admin_not_configured", "detail": "ADMIN_API_KEY is not set"},
        )

    provided_key = request.headers.get("X-Admin-Key", "")
    if not provided_key or not secrets.compare_digest(provided_key, settings.ADMIN_API_KEY):
        raise HTTPException(
            status_code=403,
            detail={"error": "forbidden", "detail": "Invalid admin API key"},
        )
