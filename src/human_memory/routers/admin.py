"""Admin endpoints: backup, namespace status, freeze/thaw."""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from human_memory.config import settings
from human_memory.database import get_connection
from human_memory.middleware.admin_auth import require_admin_key
from human_memory.services import namespace_service

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin_key)])


@router.post("/backup")
async def create_backup():
    """Create an atomic backup of the database using sqlite3.Connection.backup()."""
    backup_dir = Path(settings.BACKUP_PATH)
    backup_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_filename = f"human_memory_{timestamp}.db"
    backup_path = backup_dir / backup_filename

    # Use sqlite3 backup API — atomic, handles WAL correctly
    source = get_connection()
    try:
        dest = sqlite3.connect(str(backup_path))
        try:
            source.backup(dest)
        finally:
            dest.close()
    finally:
        source.close()

    size_bytes = backup_path.stat().st_size

    return {
        "path": str(backup_path),
        "size_bytes": size_bytes,
        "timestamp": timestamp,
    }


@router.get("/namespace/{namespace_id}/status")
async def get_namespace_status(namespace_id: str):
    """Get namespace status including quota usage."""
    status = namespace_service.get_namespace_status(namespace_id)
    if status is None:
        raise HTTPException(
            status_code=404,
            detail={"error": "not_found", "detail": f"Namespace {namespace_id} not found"},
        )
    return status


class SetWritableRequest(BaseModel):
    writable: bool


@router.post("/namespace/{namespace_id}/set-writable")
async def set_namespace_writable(namespace_id: str, request: SetWritableRequest):
    """Freeze or thaw a namespace."""
    result = namespace_service.set_namespace_writable(namespace_id, request.writable)
    if result is None:
        raise HTTPException(
            status_code=404,
            detail={"error": "not_found", "detail": f"Namespace {namespace_id} not found"},
        )
    return result
