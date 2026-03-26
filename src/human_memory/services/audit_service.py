"""Audit logging: every operation logged with metadata, never values (Step 6)."""

import uuid

from human_memory.database import get_connection


def log_operation(
    issuer_id: str,
    operation: str,
    namespace_id: str,
    key: str | None = None,
    size_bytes: int | None = None,
    result: str = "success",
    token_jti: str | None = None,
) -> None:
    """Write an immutable audit log entry. Never includes stored values."""
    entry_id = f"aud_{uuid.uuid4().hex[:16]}"
    conn = get_connection()
    try:
        conn.execute(
            """INSERT INTO audit_log
               (id, issuer_id, operation, namespace_id, key, size_bytes, result, token_jti)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (entry_id, issuer_id, operation, namespace_id, key, size_bytes, result, token_jti),
        )
        conn.commit()
    finally:
        conn.close()


def get_audit_log(
    namespace_id: str,
    limit: int = 50,
    cursor: str | None = None,
) -> dict:
    """Retrieve audit log entries for a namespace, paginated.

    Returns {"entries": [...], "next_cursor": str | None}.
    """
    conn = get_connection()
    try:
        if cursor:
            rows = conn.execute(
                """SELECT id, timestamp, issuer_id, operation, key, size_bytes, result, token_jti
                   FROM audit_log
                   WHERE namespace_id = ? AND timestamp < ?
                   ORDER BY timestamp DESC
                   LIMIT ?""",
                (namespace_id, cursor, limit + 1),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT id, timestamp, issuer_id, operation, key, size_bytes, result, token_jti
                   FROM audit_log
                   WHERE namespace_id = ?
                   ORDER BY timestamp DESC
                   LIMIT ?""",
                (namespace_id, limit + 1),
            ).fetchall()

        entries = []
        next_cursor = None

        for i, row in enumerate(rows):
            if i >= limit:
                next_cursor = row["timestamp"]
                break
            entries.append(
                {
                    "id": row["id"],
                    "timestamp": row["timestamp"],
                    "issuer_id": row["issuer_id"],
                    "operation": row["operation"],
                    "key": row["key"],
                    "size_bytes": row["size_bytes"],
                    "result": row["result"],
                    "token_jti": row["token_jti"],
                }
            )

        return {"entries": entries, "next_cursor": next_cursor}
    finally:
        conn.close()
