"""Audit logging: every operation logged with metadata, never values (Step 6)."""

import sqlite3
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
    conn: sqlite3.Connection | None = None,
) -> None:
    """Write an immutable audit log entry. Never includes stored values.

    If conn is provided, uses it without committing (caller manages transaction).
    If conn is None, creates and commits its own connection.
    """
    entry_id = f"aud_{uuid.uuid4().hex[:16]}"
    own_conn = conn is None
    if own_conn:
        conn = get_connection()
    try:
        conn.execute(
            """INSERT INTO audit_log
               (id, seq, issuer_id, operation, namespace_id, key, size_bytes, result, token_jti)
               VALUES (?, (SELECT COALESCE(MAX(seq), 0) + 1 FROM audit_log), ?, ?, ?, ?, ?, ?, ?)""",
            (entry_id, issuer_id, operation, namespace_id, key, size_bytes, result, token_jti),
        )
        if own_conn:
            conn.commit()
    finally:
        if own_conn:
            conn.close()


def get_audit_log(
    namespace_id: str,
    limit: int = 50,
    cursor: str | None = None,
) -> dict:
    """Retrieve audit log entries for a namespace, paginated by seq cursor.

    Returns {"entries": [...], "next_cursor": str | None}.
    Cursor is a stringified seq integer for reliable ordering.
    """
    conn = get_connection()
    try:
        if cursor:
            cursor_seq = int(cursor)
            rows = conn.execute(
                """SELECT id, timestamp, seq, issuer_id, operation, key, size_bytes, result, token_jti
                   FROM audit_log
                   WHERE namespace_id = ? AND seq < ?
                   ORDER BY seq DESC
                   LIMIT ?""",
                (namespace_id, cursor_seq, limit + 1),
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT id, timestamp, seq, issuer_id, operation, key, size_bytes, result, token_jti
                   FROM audit_log
                   WHERE namespace_id = ?
                   ORDER BY seq DESC
                   LIMIT ?""",
                (namespace_id, limit + 1),
            ).fetchall()

        entries = []
        next_cursor = None

        for i, row in enumerate(rows):
            if i >= limit:
                next_cursor = str(row["seq"])
                break
            entries.append(
                {
                    "id": row["id"],
                    "timestamp": row["timestamp"],
                    "seq": row["seq"],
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
