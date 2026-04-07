"""SQLite database setup, connection management, schema initialization, and migrations."""

import json
import sqlite3
import uuid
import structlog
from pathlib import Path
from typing import Any

from human_memory.config import settings

log = structlog.get_logger()

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY,
    email TEXT UNIQUE,
    namespace_id TEXT NOT NULL UNIQUE,
    account_type TEXT NOT NULL DEFAULT 'direct',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_accounts_email ON accounts(email);

CREATE TABLE IF NOT EXISTS memory_entries (
    id TEXT PRIMARY KEY,
    namespace_id TEXT NOT NULL,
    key TEXT NOT NULL,
    value_json TEXT NOT NULL,
    metadata_json TEXT DEFAULT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    size_bytes INTEGER NOT NULL,
    created_by_jti TEXT DEFAULT NULL,
    last_modified_by_jti TEXT DEFAULT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE(namespace_id, key)
);
CREATE INDEX IF NOT EXISTS idx_memory_namespace ON memory_entries(namespace_id);
CREATE INDEX IF NOT EXISTS idx_memory_namespace_prefix ON memory_entries(namespace_id, key);
CREATE INDEX IF NOT EXISTS idx_memory_namespace_updated ON memory_entries(namespace_id, updated_at);

CREATE TABLE IF NOT EXISTS namespace_status (
    namespace_id TEXT PRIMARY KEY,
    writable INTEGER NOT NULL DEFAULT 1,
    migration_state TEXT NOT NULL DEFAULT 'normal',
    total_bytes INTEGER NOT NULL DEFAULT 0,
    document_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS audit_log (
    id TEXT PRIMARY KEY,
    timestamp TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    seq INTEGER,
    issuer_id TEXT NOT NULL,
    operation TEXT NOT NULL,
    namespace_id TEXT NOT NULL,
    key TEXT,
    size_bytes INTEGER,
    result TEXT NOT NULL,
    token_jti TEXT
);
CREATE INDEX IF NOT EXISTS idx_audit_namespace ON audit_log(namespace_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_audit_token_jti ON audit_log(token_jti);
-- idx_audit_namespace_seq created by v4 migration (requires seq column)

CREATE TABLE IF NOT EXISTS revoked_tokens (
    jti TEXT PRIMARY KEY,
    revoked_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS personal_access_tokens (
    jti TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id),
    name TEXT NOT NULL,
    scopes_json TEXT NOT NULL,
    prefixes_json TEXT DEFAULT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    expires_at TEXT NOT NULL,
    last_used_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_pat_account ON personal_access_tokens(account_id);

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_account ON sessions(account_id);

CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
    key, value_text, metadata_text, namespace_id UNINDEXED
);

CREATE TABLE IF NOT EXISTS replay_jti (
    jti TEXT PRIMARY KEY,
    expires_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
"""

# Schema version for the baseline schema above.
BASELINE_VERSION = 1

# Migration registry: list of (version, description, callable).
# Each callable receives a sqlite3.Connection and runs within a transaction.
# Add new migrations here as the schema evolves.


def _migrate_v1_to_v2(conn: sqlite3.Connection) -> None:
    """Add AC integration tables: namespace bindings and consent ref revocation."""
    conn.execute("""
        CREATE TABLE ac_namespace_bindings (
            ac_human_id_hash TEXT PRIMARY KEY,
            namespace_id TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
        )
    """)
    conn.execute("CREATE INDEX idx_acbind_namespace ON ac_namespace_bindings(namespace_id)")
    conn.execute("""
        CREATE TABLE revoked_consent_refs (
            consent_ref TEXT PRIMARY KEY,
            revoked_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
        )
    """)


def _migrate_v2_to_v3(conn: sqlite3.Connection) -> None:
    """Add prefixes_json column to personal_access_tokens for prefix scoping."""
    # Check if column already exists (fresh DBs get it from SCHEMA_SQL)
    columns = {
        row[1] for row in conn.execute("PRAGMA table_info(personal_access_tokens)").fetchall()
    }
    if "prefixes_json" not in columns:
        conn.execute(
            "ALTER TABLE personal_access_tokens ADD COLUMN prefixes_json TEXT DEFAULT NULL"
        )


def _migrate_v3_to_v4(conn: sqlite3.Connection) -> None:
    """Add audit_log.seq column for reliable pagination and replay_jti table."""
    # 1. Add seq column to audit_log if not present
    columns = {row[1] for row in conn.execute("PRAGMA table_info(audit_log)").fetchall()}
    if "seq" not in columns:
        conn.execute("ALTER TABLE audit_log ADD COLUMN seq INTEGER")

    # 2. Backfill seq for existing rows ordered by timestamp then id
    conn.execute("""
        UPDATE audit_log SET seq = (
            SELECT COUNT(*)
            FROM audit_log a2
            WHERE a2.timestamp < audit_log.timestamp
               OR (a2.timestamp = audit_log.timestamp AND a2.id <= audit_log.id)
        )
    """)

    # 3. Create index for seq-based pagination
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_audit_namespace_seq ON audit_log(namespace_id, seq DESC)"
    )

    # 4. Create replay_jti table for persistent replay guard
    conn.execute("""
        CREATE TABLE IF NOT EXISTS replay_jti (
            jti TEXT PRIMARY KEY,
            expires_at REAL NOT NULL
        )
    """)


def _migrate_v4_to_v5(conn: sqlite3.Connection) -> None:
    """Add provenance tracking columns to memory_entries."""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(memory_entries)").fetchall()}
    if "created_by_jti" not in columns:
        conn.execute("ALTER TABLE memory_entries ADD COLUMN created_by_jti TEXT DEFAULT NULL")
    if "last_modified_by_jti" not in columns:
        conn.execute("ALTER TABLE memory_entries ADD COLUMN last_modified_by_jti TEXT DEFAULT NULL")


def _migrate_v5_to_v6(conn: sqlite3.Connection) -> None:
    """Rebuild FTS5 index with namespace_id UNINDEXED for namespace-scoped search."""
    conn.execute("DROP TABLE IF EXISTS memory_fts")
    conn.execute("""
        CREATE VIRTUAL TABLE memory_fts USING fts5(
            key, value_text, metadata_text, namespace_id UNINDEXED
        )
    """)
    # Rebuild the FTS index from memory_entries
    old_factory = conn.row_factory
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT rowid, key, value_json, metadata_json, namespace_id FROM memory_entries"
    ).fetchall()
    conn.row_factory = old_factory
    for row in rows:
        value = json.loads(row["value_json"]) if row["value_json"] else None
        metadata = json.loads(row["metadata_json"]) if row["metadata_json"] else None
        value_text = extract_text_from_json(value)
        meta_text = extract_text_from_json(metadata) if metadata else ""
        conn.execute(
            "INSERT INTO memory_fts(rowid, key, value_text, metadata_text, namespace_id) "
            "VALUES(?, ?, ?, ?, ?)",
            (row["rowid"], row["key"], value_text, meta_text, row["namespace_id"]),
        )


def _migrate_v6_to_v7(conn: sqlite3.Connection) -> None:
    """Brokered account model: nullable email + account_type column on accounts.

    SQLite cannot ALTER COLUMN to drop NOT NULL, so we recreate the table.
    Steps: create new table, copy data, drop original, rename, recreate indexes.
    """
    # 1. Check if account_type column already exists (fresh DBs get it from SCHEMA_SQL)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(accounts)").fetchall()}
    if "account_type" in columns:
        return  # Already migrated (fresh DB)

    # 2. Create new table with nullable email and account_type
    # Note: PRAGMA foreign_keys=OFF is handled by _run_migrations() before BEGIN
    conn.execute("""
        CREATE TABLE accounts_new (
            id TEXT PRIMARY KEY,
            email TEXT UNIQUE,
            namespace_id TEXT NOT NULL UNIQUE,
            account_type TEXT NOT NULL DEFAULT 'direct',
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
        )
    """)

    # 4. Copy all existing data (all existing accounts are 'direct')
    # Use the columns that actually exist in the source table
    src_columns = {row[1] for row in conn.execute("PRAGMA table_info(accounts)").fetchall()}
    if "namespace_id" in src_columns and "created_at" in src_columns:
        conn.execute("""
            INSERT INTO accounts_new (id, email, namespace_id, account_type, created_at)
            SELECT id, email, namespace_id, 'direct', created_at FROM accounts
        """)
    elif "namespace_id" in src_columns:
        conn.execute("""
            INSERT INTO accounts_new (id, email, namespace_id, account_type)
            SELECT id, email, namespace_id, 'direct' FROM accounts
        """)
    else:
        # Minimal schema (pre-versioning legacy) — only id and email exist
        # Generate namespace_id for any existing rows
        old_factory = conn.row_factory
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT id, email FROM accounts").fetchall()
        conn.row_factory = old_factory
        for row in rows:
            ns_id = f"ns_{uuid.uuid4().hex}"
            conn.execute(
                "INSERT INTO accounts_new (id, email, namespace_id, account_type) "
                "VALUES (?, ?, ?, 'direct')",
                (row["id"], row["email"], ns_id),
            )

    # 5. Drop original and rename
    conn.execute("DROP TABLE accounts")
    conn.execute("ALTER TABLE accounts_new RENAME TO accounts")

    # 6. Recreate indexes
    conn.execute("CREATE INDEX idx_accounts_email ON accounts(email)")

    # 7. Integrity check (foreign_keys re-enabled by _run_migrations after COMMIT)
    result = conn.execute("PRAGMA foreign_key_check").fetchall()
    if result:
        raise RuntimeError(f"Foreign key check failed after accounts migration: {result}")


def _migrate_v7_to_v8(conn: sqlite3.Connection) -> None:
    """Add index on audit_log.token_jti for per-token usage count queries."""
    conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_token_jti ON audit_log(token_jti)")


MIGRATIONS: list[tuple[int, str, Any]] = [
    (2, "AC integration: namespace bindings and consent ref revocation", _migrate_v1_to_v2),
    (3, "PAT prefix scoping", _migrate_v2_to_v3),
    (4, "Audit seq column and replay guard persistence", _migrate_v3_to_v4),
    (5, "Provenance tracking: created_by_jti and last_modified_by_jti", _migrate_v4_to_v5),
    (6, "FTS5 namespace isolation: rebuild with namespace_id UNINDEXED", _migrate_v5_to_v6),
    (7, "Brokered account model: nullable email + account_type", _migrate_v6_to_v7),
    (8, "Index on audit_log.token_jti for usage count queries", _migrate_v7_to_v8),
]


def get_database_path() -> Path:
    return Path(settings.DATABASE_PATH)


def _get_current_version(conn: sqlite3.Connection) -> int:
    """Get the current schema version, or 0 if no version has been recorded."""
    row = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
    return row[0] if row[0] is not None else 0


def _run_migrations(db_path: Path) -> None:
    """Run any pending migrations above the current schema version.

    Uses isolation_level=None (manual transaction control) so that DDL
    statements like CREATE TABLE can be rolled back on failure.
    """
    conn = sqlite3.connect(str(db_path), isolation_level=None)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")

        current = _get_current_version(conn)

        if current == 0:
            # Fresh DB or pre-versioning DB — record baseline version
            conn.execute("INSERT INTO schema_version (version) VALUES (?)", (BASELINE_VERSION,))
            current = BASELINE_VERSION
            log.info("schema_version_initialized", version=current)

        # Migrations that need PRAGMA foreign_keys=OFF (table recreation).
        # The PRAGMA is a no-op inside a transaction, so we toggle it outside.
        _fk_off_migrations = {7}

        for version, description, migrate_fn in MIGRATIONS:
            if version > current:
                log.info("schema_migration_starting", version=version, description=description)
                try:
                    if version in _fk_off_migrations:
                        conn.execute("PRAGMA foreign_keys=OFF")
                    conn.execute("BEGIN IMMEDIATE")
                    migrate_fn(conn)
                    conn.execute("INSERT INTO schema_version (version) VALUES (?)", (version,))
                    conn.execute("COMMIT")
                    if version in _fk_off_migrations:
                        conn.execute("PRAGMA foreign_keys=ON")
                    log.info("schema_migration_complete", version=version)
                except Exception:  # pylint: disable=broad-except
                    try:
                        conn.execute("ROLLBACK")
                    except sqlite3.Error:
                        pass
                    if version in _fk_off_migrations:
                        conn.execute("PRAGMA foreign_keys=ON")
                    log.exception("schema_migration_failed", version=version)
                    raise

        final = _get_current_version(conn)
        log.info("schema_ready", version=final)
    finally:
        conn.close()


def init_database() -> None:
    """Initialize the database: create directory, file, WAL mode, schema, and run migrations."""
    db_path = get_database_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        integrity = conn.execute("PRAGMA integrity_check").fetchone()
        if integrity and integrity[0] != "ok":
            raise RuntimeError(f"Database integrity check failed: {integrity[0]}")
        conn.executescript(SCHEMA_SQL)
        conn.commit()
    finally:
        conn.close()

    _run_migrations(db_path)


def extract_text_from_json(value: Any) -> str:
    """Flatten a JSON value into searchable plaintext.

    Extraction rules (from phase-1.5-plan.md):
    - String values: included as-is
    - Object keys: included (they carry semantic meaning)
    - Numbers and booleans: included as their string representation
    - Arrays: each element extracted recursively
    - Nested objects: keys and values extracted recursively, flattened
    - JSON structural characters excluded
    """
    tokens: list[str] = []
    _extract_recursive(value, tokens)
    return " ".join(tokens)


def _extract_recursive(value: Any, tokens: list[str]) -> None:
    """Recursively extract text tokens from a JSON value."""
    if isinstance(value, str):
        tokens.append(value)
    elif isinstance(value, bool):
        tokens.append(str(value).lower())
    elif isinstance(value, (int, float)):
        tokens.append(str(value))
    elif isinstance(value, dict):
        for k, v in value.items():
            tokens.append(k)
            _extract_recursive(v, tokens)
    elif isinstance(value, list):
        for item in value:
            _extract_recursive(item, tokens)
    # None and other types are silently skipped


def get_connection() -> sqlite3.Connection:
    """Get a new synchronous SQLite connection with standard pragmas."""
    db_path = get_database_path()
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn
