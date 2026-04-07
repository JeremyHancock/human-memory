"""Core memory operations: store, retrieve, list (Step 5)."""

import base64
import hashlib
import json
import uuid
from typing import Any

from human_memory.database import extract_text_from_json, get_connection
from human_memory.services import audit_service, namespace_service
from human_memory.utils.json_canon import (
    CanonicalizationError,
    canonical_size_bytes,
    validate_key,
    validate_metadata,
)


class MemoryOperationError(Exception):
    """Base error for memory operations."""

    def __init__(
        self, error_code: str, detail: str, status_code: int = 400, extra: dict | None = None
    ):
        self.error_code = error_code
        self.detail = detail
        self.status_code = status_code
        self.extra = extra or {}
        super().__init__(detail)


def _check_prefix_access(key: str, allowed_prefixes: list[str] | None) -> None:
    """Raise MemoryOperationError if key is outside allowed prefixes."""
    if allowed_prefixes is None:
        return
    if any(key.startswith(p) for p in allowed_prefixes):
        return
    raise MemoryOperationError(
        "prefix_not_allowed",
        f"Token prefix scope does not allow access to key '{key}'",
        status_code=403,
        extra={"allowed_prefixes": allowed_prefixes},
    )


def _build_prefix_filter_sql(
    allowed_prefixes: list[str] | None,
    params: list,
    key_column: str = "key",
) -> str:
    """Build SQL WHERE fragment for prefix filtering. Returns empty string if no filter."""
    if allowed_prefixes is None:
        return ""
    clauses = []
    for p in allowed_prefixes:
        escaped = p.replace("%", "\\%").replace("_", "\\_")
        clauses.append(f"{key_column} LIKE ?")
        params.append(f"{escaped}%")
    return f" AND ({' OR '.join(clauses)})"


def store(
    namespace_id: str,
    key: str,
    value: Any,
    metadata: dict[str, Any] | None = None,
    if_revision: int | None = None,
    issuer_id: str = "human-memory",
    token_jti: str | None = None,
    allowed_prefixes: list[str] | None = None,
) -> dict:
    """Store a JSON document at a key. Returns store response dict.

    Raises MemoryOperationError for all validation/quota/revision failures.
    """
    # Validate key
    key_error = validate_key(key)
    if key_error:
        raise MemoryOperationError("invalid_key", key_error, status_code=422)

    # Prefix scoping check
    _check_prefix_access(key, allowed_prefixes)

    # Validate metadata
    meta_error = validate_metadata(metadata)
    if meta_error:
        raise MemoryOperationError("metadata_too_large", meta_error, status_code=413)

    # Canonicalize value
    try:
        canonical_json, size_bytes = canonical_size_bytes(value)
    except CanonicalizationError as e:
        raise MemoryOperationError("invalid_json", str(e), status_code=422) from e

    # Check namespace writable
    if not namespace_service.check_writable(namespace_id):
        raise MemoryOperationError(
            "namespace_frozen", "Namespace is frozen for migration", status_code=503
        )

    # Ensure namespace exists
    namespace_service.ensure_namespace_exists(namespace_id)

    # Serialize metadata
    metadata_json = None
    if metadata:
        metadata_json = json.dumps(metadata, separators=(",", ":"), sort_keys=True)

    conn = get_connection()
    try:
        # Check if key already exists
        existing = conn.execute(
            "SELECT id, revision, size_bytes FROM memory_entries WHERE namespace_id = ? AND key = ?",
            (namespace_id, key),
        ).fetchone()

        if existing:
            # Update path
            current_revision = existing["revision"]
            old_size = existing["size_bytes"]

            # Optimistic concurrency check
            if if_revision is not None and if_revision != current_revision:
                raise MemoryOperationError(
                    "revision_mismatch",
                    f"Expected revision {if_revision}, actual {current_revision}",
                    status_code=409,
                    extra={"expected": if_revision, "actual": current_revision},
                )

            # Quota check (update: subtract old size, add new)
            quota_error = namespace_service.check_quota_for_store(
                namespace_id, size_bytes, is_update=True, old_doc_size=old_size
            )
            if quota_error == "document_too_large":
                raise MemoryOperationError(
                    "document_too_large",
                    f"Document exceeds 256 KB limit ({size_bytes} bytes)",
                    status_code=413,
                    extra={"size_bytes": size_bytes, "limit_bytes": 256 * 1024},
                )
            elif quota_error == "quota_exceeded":
                status = namespace_service.get_namespace_status(namespace_id)
                raise MemoryOperationError(
                    "quota_exceeded",
                    "Namespace byte quota exceeded",
                    status_code=413,
                    extra={
                        "used_bytes": status["total_bytes"] if status else 0,
                        "limit_bytes": 100 * 1024 * 1024,
                    },
                )

            new_revision = current_revision + 1
            conn.execute(
                """UPDATE memory_entries
                   SET value_json = ?, metadata_json = ?, revision = ?,
                       size_bytes = ?, last_modified_by_jti = ?,
                       updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
                   WHERE namespace_id = ? AND key = ?""",
                (
                    canonical_json,
                    metadata_json,
                    new_revision,
                    size_bytes,
                    token_jti,
                    namespace_id,
                    key,
                ),
            )

            # Sync FTS index (delete old, insert new)
            rowid = conn.execute(
                "SELECT rowid FROM memory_entries WHERE namespace_id = ? AND key = ?",
                (namespace_id, key),
            ).fetchone()[0]
            value_text = extract_text_from_json(value)
            meta_text = extract_text_from_json(metadata) if metadata else ""
            conn.execute("DELETE FROM memory_fts WHERE rowid = ?", (rowid,))
            conn.execute(
                "INSERT INTO memory_fts(rowid, key, value_text, metadata_text, namespace_id) "
                "VALUES(?, ?, ?, ?, ?)",
                (rowid, key, value_text, meta_text, namespace_id),
            )
            # Update namespace stats (same transaction)
            namespace_service.update_namespace_stats(
                namespace_id, bytes_delta=size_bytes - old_size, count_delta=0, conn=conn
            )

            # Audit log (same transaction, never the value)
            audit_service.log_operation(
                issuer_id=issuer_id,
                operation="store",
                namespace_id=namespace_id,
                key=key,
                size_bytes=size_bytes,
                result="success",
                token_jti=token_jti,
                conn=conn,
            )

            conn.commit()

        else:
            # Insert path
            if if_revision is not None:
                raise MemoryOperationError(
                    "revision_mismatch",
                    f"Expected revision {if_revision}, but document does not exist",
                    status_code=409,
                    extra={"expected": if_revision, "actual": 0},
                )

            # Quota check (new doc)
            quota_error = namespace_service.check_quota_for_store(
                namespace_id, size_bytes, is_update=False
            )
            if quota_error == "document_too_large":
                raise MemoryOperationError(
                    "document_too_large",
                    f"Document exceeds 256 KB limit ({size_bytes} bytes)",
                    status_code=413,
                    extra={"size_bytes": size_bytes, "limit_bytes": 256 * 1024},
                )
            elif quota_error == "document_count_exceeded":
                status = namespace_service.get_namespace_status(namespace_id)
                raise MemoryOperationError(
                    "document_count_exceeded",
                    "Namespace document count exceeded",
                    status_code=413,
                    extra={
                        "count": status["document_count"] if status else 0,
                        "limit": 10_000,
                    },
                )
            elif quota_error == "quota_exceeded":
                status = namespace_service.get_namespace_status(namespace_id)
                raise MemoryOperationError(
                    "quota_exceeded",
                    "Namespace byte quota exceeded",
                    status_code=413,
                    extra={
                        "used_bytes": status["total_bytes"] if status else 0,
                        "limit_bytes": 100 * 1024 * 1024,
                    },
                )

            new_revision = 1
            entry_id = f"mem_{uuid.uuid4().hex[:16]}"
            conn.execute(
                """INSERT INTO memory_entries
                   (id, namespace_id, key, value_json, metadata_json, revision, size_bytes,
                    created_by_jti, last_modified_by_jti)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    entry_id,
                    namespace_id,
                    key,
                    canonical_json,
                    metadata_json,
                    new_revision,
                    size_bytes,
                    token_jti,
                    token_jti,
                ),
            )

            # Sync FTS index
            rowid = conn.execute(
                "SELECT rowid FROM memory_entries WHERE namespace_id = ? AND key = ?",
                (namespace_id, key),
            ).fetchone()[0]
            value_text = extract_text_from_json(value)
            meta_text = extract_text_from_json(metadata) if metadata else ""
            conn.execute(
                "INSERT INTO memory_fts(rowid, key, value_text, metadata_text, namespace_id) "
                "VALUES(?, ?, ?, ?, ?)",
                (rowid, key, value_text, meta_text, namespace_id),
            )

            # Update namespace stats (same transaction)
            namespace_service.update_namespace_stats(
                namespace_id, bytes_delta=size_bytes, count_delta=1, conn=conn
            )

            # Audit log (same transaction, never the value)
            audit_service.log_operation(
                issuer_id=issuer_id,
                operation="store",
                namespace_id=namespace_id,
                key=key,
                size_bytes=size_bytes,
                result="success",
                token_jti=token_jti,
                conn=conn,
            )

            conn.commit()

    finally:
        conn.close()

    content_sha256 = hashlib.sha256(canonical_json.encode()).hexdigest()

    return {
        "status": "stored",
        "key": key,
        "revision": new_revision,
        "size_bytes": size_bytes,
        "content_sha256": content_sha256,
    }


def retrieve(
    namespace_id: str,
    key: str,
    issuer_id: str = "human-memory",
    token_jti: str | None = None,
    allowed_prefixes: list[str] | None = None,
) -> dict:
    """Retrieve a document by exact key. Returns 200 with found: true/false, never 404."""
    # Validate key
    key_error = validate_key(key)
    if key_error:
        raise MemoryOperationError("invalid_key", key_error, status_code=422)

    # Prefix scoping check
    _check_prefix_access(key, allowed_prefixes)

    conn = get_connection()
    try:
        row = conn.execute(
            """SELECT key, value_json, metadata_json, revision, size_bytes,
                      created_by_jti, last_modified_by_jti, updated_at
               FROM memory_entries WHERE namespace_id = ? AND key = ?""",
            (namespace_id, key),
        ).fetchone()
    finally:
        conn.close()

    if row is None:
        audit_service.log_operation(
            issuer_id=issuer_id,
            operation="retrieve",
            namespace_id=namespace_id,
            key=key,
            result="not_found",
            token_jti=token_jti,
        )
        return {"found": False, "key": key}

    metadata = json.loads(row["metadata_json"]) if row["metadata_json"] else None

    audit_service.log_operation(
        issuer_id=issuer_id,
        operation="retrieve",
        namespace_id=namespace_id,
        key=key,
        size_bytes=row["size_bytes"],
        result="success",
        token_jti=token_jti,
    )

    return {
        "found": True,
        "key": row["key"],
        "revision": row["revision"],
        "value": json.loads(row["value_json"]),
        "size_bytes": row["size_bytes"],
        "created_by_jti": row["created_by_jti"],
        "last_modified_by_jti": row["last_modified_by_jti"],
        "updated_at": row["updated_at"],
        "metadata": metadata,
    }


def retrieve_batch(
    namespace_id: str,
    keys: list[str],
    max_keys: int,
    issuer_id: str = "human-memory",
    token_jti: str | None = None,
    allowed_prefixes: list[str] | None = None,
) -> dict:
    """Retrieve multiple documents by exact keys. Returns per-key found/not-found results."""
    if not keys:
        raise MemoryOperationError("invalid_key", "At least one key is required", status_code=422)
    if len(keys) > max_keys:
        raise MemoryOperationError(
            "invalid_key",
            f"Too many keys: {len(keys)} exceeds maximum of {max_keys}",
            status_code=422,
        )

    # Validate all keys and check prefix access upfront
    for key in keys:
        key_error = validate_key(key)
        if key_error:
            raise MemoryOperationError("invalid_key", f"Key '{key}': {key_error}", status_code=422)
        _check_prefix_access(key, allowed_prefixes)

    # Deduplicate while preserving request order
    seen = set()
    unique_keys = []
    for key in keys:
        if key not in seen:
            seen.add(key)
            unique_keys.append(key)

    # Single query for all keys
    placeholders = ",".join("?" for _ in unique_keys)
    conn = get_connection()
    try:
        rows = conn.execute(
            f"""SELECT key, value_json, metadata_json, revision, size_bytes,
                       created_by_jti, last_modified_by_jti, updated_at
                FROM memory_entries WHERE namespace_id = ? AND key IN ({placeholders})""",  # nosec B608
            [namespace_id, *unique_keys],
        ).fetchall()
    finally:
        conn.close()

    # Index results by key
    found_map = {}
    for row in rows:
        metadata = json.loads(row["metadata_json"]) if row["metadata_json"] else None
        found_map[row["key"]] = {
            "found": True,
            "key": row["key"],
            "revision": row["revision"],
            "value": json.loads(row["value_json"]),
            "size_bytes": row["size_bytes"],
            "created_by_jti": row["created_by_jti"],
            "last_modified_by_jti": row["last_modified_by_jti"],
            "updated_at": row["updated_at"],
            "metadata": metadata,
        }

    # Build results in request order, audit each key
    results = []
    for key in unique_keys:
        if key in found_map:
            results.append(found_map[key])
            audit_service.log_operation(
                issuer_id=issuer_id,
                operation="retrieve",
                namespace_id=namespace_id,
                key=key,
                size_bytes=found_map[key]["size_bytes"],
                result="success",
                token_jti=token_jti,
            )
        else:
            results.append({"found": False, "key": key})
            audit_service.log_operation(
                issuer_id=issuer_id,
                operation="retrieve",
                namespace_id=namespace_id,
                key=key,
                result="not_found",
                token_jti=token_jti,
            )

    return {"results": results}


def list_keys(
    namespace_id: str,
    prefix: str | None = None,
    limit: int = 50,
    cursor: str | None = None,
    issuer_id: str = "human-memory",
    token_jti: str | None = None,
    allowed_prefixes: list[str] | None = None,
) -> dict:
    """List keys with optional prefix filter. Returns metadata only, never values."""
    if limit < 1:
        limit = 1
    if limit > 200:
        limit = 200

    conn = get_connection()
    try:
        # Decode cursor (base64-encoded key for cursor-based pagination)
        cursor_key = None
        if cursor:
            try:
                cursor_key = base64.b64decode(cursor).decode("utf-8")
            except Exception as exc:
                raise MemoryOperationError(
                    "invalid_request", "Invalid cursor", status_code=422
                ) from exc

        # Build query
        params: list = [namespace_id]
        where_clauses = ["namespace_id = ?"]

        if prefix:
            where_clauses.append("key LIKE ?")
            # Escape LIKE wildcards in prefix, then add trailing %
            escaped = prefix.replace("%", "\\%").replace("_", "\\_")
            params.append(f"{escaped}%")

        if cursor_key:
            where_clauses.append("key > ?")
            params.append(cursor_key)

        # Token prefix scoping (silent filter)
        prefix_filter = _build_prefix_filter_sql(allowed_prefixes, params)

        where_sql = " AND ".join(where_clauses) + prefix_filter

        # Get total count (for this prefix)
        count_params: list = [namespace_id]
        count_where = ["namespace_id = ?"]
        if prefix:
            count_where.append("key LIKE ?")
            escaped = prefix.replace("%", "\\%").replace("_", "\\_")
            count_params.append(f"{escaped}%")

        count_prefix_filter = _build_prefix_filter_sql(allowed_prefixes, count_params)

        total_count = conn.execute(
            f"SELECT COUNT(*) FROM memory_entries WHERE {' AND '.join(count_where)}{count_prefix_filter}",  # nosec B608
            count_params,
        ).fetchone()[0]

        # Fetch page + 1 to detect next_cursor
        rows = conn.execute(
            f"""SELECT key, metadata_json, revision, size_bytes,
                       created_by_jti, last_modified_by_jti, updated_at
                FROM memory_entries
                WHERE {where_sql}
                ORDER BY key ASC
                LIMIT ?""",  # nosec B608
            params + [limit + 1],
        ).fetchall()

        keys = []
        next_cursor = None

        for i, row in enumerate(rows):
            if i >= limit:
                # Encode next cursor
                next_cursor = base64.b64encode(row["key"].encode("utf-8")).decode("ascii")
                break
            metadata = json.loads(row["metadata_json"]) if row["metadata_json"] else None
            keys.append(
                {
                    "key": row["key"],
                    "revision": row["revision"],
                    "size_bytes": row["size_bytes"],
                    "created_by_jti": row["created_by_jti"],
                    "last_modified_by_jti": row["last_modified_by_jti"],
                    "updated_at": row["updated_at"],
                    "metadata": metadata,
                }
            )

    finally:
        conn.close()

    audit_service.log_operation(
        issuer_id=issuer_id,
        operation="list",
        namespace_id=namespace_id,
        result="success",
        token_jti=token_jti,
    )

    return {
        "keys": keys,
        "next_cursor": next_cursor,
        "total_count": total_count,
    }


def delete_key(namespace_id: str, key: str) -> bool:
    """Delete a key (human-only, via dashboard). Returns True if deleted, False if not found."""
    if not namespace_service.check_writable(namespace_id):
        raise MemoryOperationError(
            "namespace_frozen", "Namespace is frozen for migration", status_code=503
        )

    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT size_bytes FROM memory_entries WHERE namespace_id = ? AND key = ?",
            (namespace_id, key),
        ).fetchone()
        if row is None:
            return False

        size_bytes = row["size_bytes"]

        # Remove from FTS index before deleting
        entry_rowid = conn.execute(
            "SELECT rowid FROM memory_entries WHERE namespace_id = ? AND key = ?",
            (namespace_id, key),
        ).fetchone()
        if entry_rowid:
            conn.execute("DELETE FROM memory_fts WHERE rowid = ?", (entry_rowid[0],))

        conn.execute(
            "DELETE FROM memory_entries WHERE namespace_id = ? AND key = ?",
            (namespace_id, key),
        )
        conn.commit()
    finally:
        conn.close()

    # Update namespace stats
    namespace_service.update_namespace_stats(namespace_id, bytes_delta=-size_bytes, count_delta=-1)

    # Audit the deletion
    audit_service.log_operation(
        issuer_id="human-memory",
        operation="delete",
        namespace_id=namespace_id,
        key=key,
        size_bytes=size_bytes,
        result="success",
    )

    return True


def delete_by_prefix(namespace_id: str, prefix: str | None = None) -> int:
    """Delete all keys matching prefix (or all keys if prefix is None). Returns count deleted.

    Human-only bulk operation, used by the dashboard browse UI.
    """
    if not namespace_service.check_writable(namespace_id):
        raise MemoryOperationError(
            "namespace_frozen", "Namespace is frozen for migration", status_code=503
        )

    conn = get_connection()
    try:
        # Find all matching rows
        if prefix is None:
            rows = conn.execute(
                "SELECT rowid, key, size_bytes FROM memory_entries WHERE namespace_id = ?",
                (namespace_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT rowid, key, size_bytes FROM memory_entries WHERE namespace_id = ? AND key LIKE ?",
                (namespace_id, prefix + "%"),
            ).fetchall()

        if not rows:
            return 0

        total_bytes = sum(r["size_bytes"] for r in rows)
        count = len(rows)
        rowids = [r["rowid"] for r in rows]

        # Delete from FTS index
        placeholders = ",".join("?" * len(rowids))
        conn.execute(f"DELETE FROM memory_fts WHERE rowid IN ({placeholders})", rowids)  # nosec B608

        # Delete from memory_entries
        if prefix is None:
            conn.execute(
                "DELETE FROM memory_entries WHERE namespace_id = ?",
                (namespace_id,),
            )
        else:
            conn.execute(
                "DELETE FROM memory_entries WHERE namespace_id = ? AND key LIKE ?",
                (namespace_id, prefix + "%"),
            )

        conn.commit()
    finally:
        conn.close()

    # Update namespace stats
    namespace_service.update_namespace_stats(
        namespace_id, bytes_delta=-total_bytes, count_delta=-count
    )

    # Audit as a single bulk operation
    audit_service.log_operation(
        issuer_id="human-memory",
        operation="bulk_delete",
        namespace_id=namespace_id,
        key=prefix or "*",
        size_bytes=total_bytes,
        result="success",
    )

    return count


def search(
    namespace_id: str,
    query: str,
    limit: int = 20,
    issuer_id: str = "human-memory",
    token_jti: str | None = None,
    allowed_prefixes: list[str] | None = None,
) -> dict:
    """Full-text search across a namespace. Returns snippets, never full values.

    Uses FTS5 with namespace isolation via JOIN with memory_entries.
    """
    if not query or not query.strip():
        raise MemoryOperationError(
            "invalid_request", "Search query cannot be empty", status_code=422
        )

    if limit < 1:
        limit = 1
    if limit > 200:
        limit = 200

    # Sanitize query for FTS5: strip null bytes, quote each token so special
    # characters (hyphens, colons, etc.) are treated as literals, not operators.
    clean_query = query.replace("\x00", "")
    sanitized_tokens = []
    for token in clean_query.strip().split():
        sanitized_tokens.append('"' + token.replace('"', '""') + '"')
    fts_query = " ".join(sanitized_tokens)

    conn = get_connection()
    try:
        search_params: list = [fts_query, namespace_id]
        prefix_filter = _build_prefix_filter_sql(
            allowed_prefixes, search_params, key_column="me.key"
        )

        rows = conn.execute(
            f"""SELECT
                   me.key,
                   snippet(memory_fts, 1, '<mark>', '</mark>', '...', 32) AS snippet,
                   rank,
                   me.revision,
                   me.size_bytes,
                   me.updated_at
               FROM memory_fts
               JOIN memory_entries me ON memory_fts.rowid = me.rowid
               WHERE memory_fts MATCH ?
                 AND memory_fts.namespace_id = ?{prefix_filter}
               ORDER BY rank
               LIMIT ?""",  # nosec B608
            search_params + [limit],
        ).fetchall()

        results = [
            {
                "key": row["key"],
                "snippet": row["snippet"],
                "score": round(-row["rank"], 4),
                "revision": row["revision"],
                "size_bytes": row["size_bytes"],
                "updated_at": row["updated_at"],
            }
            for row in rows
        ]
    finally:
        conn.close()

    audit_service.log_operation(
        issuer_id=issuer_id,
        operation="search",
        namespace_id=namespace_id,
        key=query,
        size_bytes=len(results),
        result="success",
        token_jti=token_jti,
    )

    return {
        "results": results,
        "query": query,
        "total_results": len(results),
    }


def get_top_prefixes(
    namespace_id: str,
    max_prefixes: int = 20,
    allowed_prefixes: list[str] | None = None,
) -> list[dict]:
    """Get top-level key prefixes with counts. Shared by briefing endpoint and dashboard."""
    conn = get_connection()
    try:
        params: list = [namespace_id]
        prefix_filter = _build_prefix_filter_sql(allowed_prefixes, params)
        rows = conn.execute(
            f"""SELECT
                   SUBSTR(key, 1, INSTR(key, '/')) AS prefix,
                   COUNT(*) AS count
               FROM memory_entries
               WHERE namespace_id = ? AND INSTR(key, '/') > 0{prefix_filter}
               GROUP BY prefix
               ORDER BY count DESC
               LIMIT ?""",  # nosec B608
            params + [max_prefixes],
        ).fetchall()
        return [{"prefix": row["prefix"], "count": row["count"]} for row in rows]
    finally:
        conn.close()


def get_recent_keys(
    namespace_id: str,
    limit: int = 10,
    allowed_prefixes: list[str] | None = None,
) -> list[dict]:
    """Get most recently updated keys with metadata. Used by briefing endpoint."""
    conn = get_connection()
    try:
        params: list = [namespace_id]
        prefix_filter = _build_prefix_filter_sql(allowed_prefixes, params)
        rows = conn.execute(
            f"""SELECT key, revision, size_bytes, updated_at
               FROM memory_entries
               WHERE namespace_id = ?{prefix_filter}
               ORDER BY updated_at DESC
               LIMIT ?""",  # nosec B608
            params + [limit],
        ).fetchall()
        return [
            {
                "key": row["key"],
                "revision": row["revision"],
                "size_bytes": row["size_bytes"],
                "updated_at": row["updated_at"],
            }
            for row in rows
        ]
    finally:
        conn.close()


def get_last_activity(namespace_id: str) -> str | None:
    """Get the timestamp of the most recent write in a namespace."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT MAX(updated_at) AS last FROM memory_entries WHERE namespace_id = ?",
            (namespace_id,),
        ).fetchone()
        return row["last"] if row and row["last"] else None
    finally:
        conn.close()


def _get_prefix_scoped_stats(namespace_id: str, allowed_prefixes: list[str]) -> dict:
    """Get document count and total bytes for keys matching allowed prefixes."""
    conn = get_connection()
    try:
        params: list = [namespace_id]
        prefix_filter = _build_prefix_filter_sql(allowed_prefixes, params)
        row = conn.execute(
            f"""SELECT COUNT(*) as cnt, COALESCE(SUM(size_bytes), 0) as total
                FROM memory_entries
                WHERE namespace_id = ?{prefix_filter}""",  # nosec B608
            params,
        ).fetchone()
        return {"document_count": row["cnt"], "total_bytes": row["total"]}
    finally:
        conn.close()


def briefing(
    namespace_id: str,
    issuer_id: str = "human-memory",
    token_jti: str | None = None,
    allowed_prefixes: list[str] | None = None,
) -> dict:
    """Namespace briefing for agent context injection.

    Returns a compact structured summary: counts, quota, top prefixes, recent keys.
    """
    scoped_stats = (
        _get_prefix_scoped_stats(namespace_id, allowed_prefixes)
        if allowed_prefixes is not None
        else None
    )
    usage = namespace_service.get_namespace_usage(namespace_id)
    top_prefixes = get_top_prefixes(namespace_id, allowed_prefixes=allowed_prefixes)
    recent_keys = get_recent_keys(namespace_id, allowed_prefixes=allowed_prefixes)
    last_activity = get_last_activity(namespace_id)

    audit_service.log_operation(
        issuer_id=issuer_id,
        operation="briefing",
        namespace_id=namespace_id,
        result="success",
        token_jti=token_jti,
    )

    doc_count = (
        scoped_stats["document_count"] if scoped_stats is not None else usage["document_count"]
    )
    total_bytes = scoped_stats["total_bytes"] if scoped_stats is not None else usage["total_bytes"]

    return {
        "total_documents": doc_count,
        "total_bytes": total_bytes,
        "last_activity": last_activity,
        "top_prefixes": top_prefixes,
        "recent_keys": recent_keys,
        "quota": {
            "used_bytes": usage["total_bytes"],
            "max_bytes": usage["max_bytes"],
            "used_documents": usage["document_count"],
            "max_documents": usage["max_documents"],
        },
    }
