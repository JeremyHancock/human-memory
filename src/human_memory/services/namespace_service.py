"""Namespace status and quota enforcement (Step 5 support)."""

import sqlite3

from human_memory.config import settings
from human_memory.database import get_connection


def get_namespace_status(namespace_id: str) -> dict | None:
    """Get namespace status including quota usage. Returns dict or None."""
    conn = get_connection()
    try:
        row = conn.execute(
            """SELECT namespace_id, writable, migration_state, total_bytes,
                      document_count, updated_at
               FROM namespace_status WHERE namespace_id = ?""",
            (namespace_id,),
        ).fetchone()
        if row is None:
            return None
        return {
            "namespace_id": row["namespace_id"],
            "writable": bool(row["writable"]),
            "migration_state": row["migration_state"],
            "total_bytes": row["total_bytes"],
            "document_count": row["document_count"],
            "updated_at": row["updated_at"],
        }
    finally:
        conn.close()


def ensure_namespace_exists(namespace_id: str) -> None:
    """Create namespace_status row if it doesn't exist."""
    conn = get_connection()
    try:
        conn.execute(
            "INSERT OR IGNORE INTO namespace_status (namespace_id) VALUES (?)",
            (namespace_id,),
        )
        conn.commit()
    finally:
        conn.close()


def check_writable(namespace_id: str) -> bool:
    """Check if a namespace is writable (not frozen)."""
    status = get_namespace_status(namespace_id)
    if status is None:
        return True  # New namespace, will be created on first write
    return status["writable"]


def check_quota_for_store(
    namespace_id: str,
    new_doc_size: int,
    is_update: bool,
    old_doc_size: int = 0,
) -> str | None:
    """Check if a store operation would exceed quotas.

    Returns None if OK, or an error type string if exceeded.
    Returns tuple of (error_type, details_dict) or None.
    """
    status = get_namespace_status(namespace_id)
    if status is None:
        # New namespace — check just the doc size
        if new_doc_size > settings.DOCUMENT_MAX_BYTES:
            return "document_too_large"
        return None

    # Document count check (only for new docs)
    if not is_update and status["document_count"] >= settings.NAMESPACE_MAX_DOCUMENTS:
        return "document_count_exceeded"

    # Namespace byte quota check
    projected_bytes = status["total_bytes"] - old_doc_size + new_doc_size
    if projected_bytes > settings.NAMESPACE_MAX_BYTES:
        return "quota_exceeded"

    # Individual doc size check
    if new_doc_size > settings.DOCUMENT_MAX_BYTES:
        return "document_too_large"

    return None


def update_namespace_stats(
    namespace_id: str,
    bytes_delta: int,
    count_delta: int,
    conn: sqlite3.Connection | None = None,
) -> None:
    """Update namespace usage stats after a store or delete.

    If conn is provided, uses it without committing (caller manages transaction).
    If conn is None, creates and commits its own connection.
    """
    own_conn = conn is None
    if own_conn:
        conn = get_connection()
    try:
        conn.execute(
            """UPDATE namespace_status
               SET total_bytes = MAX(0, total_bytes + ?),
                   document_count = MAX(0, document_count + ?),
                   updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
               WHERE namespace_id = ?""",
            (bytes_delta, count_delta, namespace_id),
        )
        if own_conn:
            conn.commit()
    finally:
        if own_conn:
            conn.close()


def get_namespace_usage(namespace_id: str) -> dict:
    """Get human-friendly namespace usage stats for the dashboard."""
    status = get_namespace_status(namespace_id)
    if status is None:
        return {
            "total_bytes": 0,
            "max_bytes": settings.NAMESPACE_MAX_BYTES,
            "document_count": 0,
            "max_documents": settings.NAMESPACE_MAX_DOCUMENTS,
        }
    return {
        "total_bytes": status["total_bytes"],
        "max_bytes": settings.NAMESPACE_MAX_BYTES,
        "document_count": status["document_count"],
        "max_documents": settings.NAMESPACE_MAX_DOCUMENTS,
    }


def set_namespace_writable(namespace_id: str, writable: bool) -> dict | None:
    """Set a namespace's writable flag (freeze/thaw). Returns updated status or None if not found."""
    conn = get_connection()
    try:
        cursor = conn.execute(
            """UPDATE namespace_status
               SET writable = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
               WHERE namespace_id = ?""",
            (1 if writable else 0, namespace_id),
        )
        conn.commit()
        if cursor.rowcount == 0:
            return None
        return get_namespace_status(namespace_id)
    finally:
        conn.close()
