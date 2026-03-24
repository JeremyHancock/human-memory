"""Admin endpoints: backup, namespace status, freeze/thaw."""

import shutil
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
    """Checkpoint WAL and copy the database to the backup directory."""
    db_path = Path(settings.DATABASE_PATH)
    backup_dir = Path(settings.BACKUP_PATH)
    backup_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_filename = f"human_memory_{timestamp}.db"
    backup_path = backup_dir / backup_filename

    # Checkpoint WAL before copying
    conn = get_connection()
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        conn.close()

    # Copy database file
    shutil.copy2(str(db_path), str(backup_path))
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
