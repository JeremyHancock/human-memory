"""Service credential validation for AC integration endpoints."""

import secrets

from fastapi import HTTPException, Request

from human_memory.config import settings


async def require_service_credential(request: Request) -> None:
    """FastAPI dependency: validate the AC service credential.

    Extracts Bearer token from Authorization header and compares against
    AC_SERVICE_KEY using timing-safe comparison. Same pattern as require_admin_key.

    Raises 401 for missing/invalid credentials or if AC integration is not configured.
    """
    if not settings.AC_SERVICE_KEY:
        raise HTTPException(
            status_code=401,
            detail={"error": "unauthorized", "detail": "AC integration not configured"},
        )

    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail={"error": "unauthorized", "detail": "Missing or invalid Authorization header"},
        )

    provided = auth_header[7:]
    if not secrets.compare_digest(provided, settings.AC_SERVICE_KEY):
        raise HTTPException(
            status_code=401,
            detail={"error": "unauthorized", "detail": "Invalid service credential"},
        )
