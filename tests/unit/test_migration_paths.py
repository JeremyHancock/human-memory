"""Tests for schema migration on existing databases.

These tests create databases at each prior schema version and verify
that init_database() successfully migrates them to the current version.
This catches bugs where SCHEMA_SQL references columns or indexes that
only exist after a migration runs — the exact bug that caused a
production 502 (PR #6 → #9).
"""

import sqlite3
from pathlib import Path

from human_memory.database import init_database

# The v1 baseline schema — what a fresh database looked like before any
# migrations. No seq column, no prefixes_json, no AC tables, no replay_jti.
V1_SCHEMA = """
CREATE TABLE accounts (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    namespace_id TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX idx_accounts_email ON accounts(email);

CREATE TABLE memory_entries (
    id TEXT PRIMARY KEY,
    namespace_id TEXT NOT NULL,
    key TEXT NOT NULL,
    value_json TEXT NOT NULL,
    metadata_json TEXT DEFAULT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    size_bytes INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE(namespace_id, key)
);
CREATE INDEX idx_memory_namespace ON memory_entries(namespace_id);
CREATE INDEX idx_memory_namespace_prefix ON memory_entries(namespace_id, key);
CREATE INDEX idx_memory_namespace_updated ON memory_entries(namespace_id, updated_at);

CREATE TABLE namespace_status (
    namespace_id TEXT PRIMARY KEY,
    writable INTEGER NOT NULL DEFAULT 1,
    migration_state TEXT NOT NULL DEFAULT 'normal',
    total_bytes INTEGER NOT NULL DEFAULT 0,
    document_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE audit_log (
    id TEXT PRIMARY KEY,
    timestamp TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    issuer_id TEXT NOT NULL,
    operation TEXT NOT NULL,
    namespace_id TEXT NOT NULL,
    key TEXT,
    size_bytes INTEGER,
    result TEXT NOT NULL,
    token_jti TEXT
);
CREATE INDEX idx_audit_namespace ON audit_log(namespace_id, timestamp);

CREATE TABLE revoked_tokens (
    jti TEXT PRIMARY KEY,
    revoked_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    expires_at TEXT NOT NULL
);

CREATE TABLE personal_access_tokens (
    jti TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id),
    name TEXT NOT NULL,
    scopes_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    expires_at TEXT NOT NULL,
    last_used_at TEXT
);
CREATE INDEX idx_pat_account ON personal_access_tokens(account_id);

CREATE TABLE sessions (
    id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    expires_at TEXT NOT NULL
);
CREATE INDEX idx_sessions_account ON sessions(account_id);

CREATE VIRTUAL TABLE memory_fts USING fts5(
    key, value_text, metadata_text
);

CREATE TABLE schema_version (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
"""


def _create_v1_db(db_path: str) -> None:
    """Create a database at schema version 1 (baseline, no migrations)."""
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(V1_SCHEMA)
        conn.execute("INSERT INTO schema_version (version) VALUES (1)")
        conn.commit()
    finally:
        conn.close()


def _create_v2_db(db_path: str) -> None:
    """Create a database at schema version 2 (AC tables added)."""
    _create_v1_db(db_path)
    conn = sqlite3.connect(db_path)
    try:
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
        conn.execute("INSERT INTO schema_version (version) VALUES (2)")
        conn.commit()
    finally:
        conn.close()


def _create_v3_db(db_path: str) -> None:
    """Create a database at schema version 3 (prefix scoping added)."""
    _create_v2_db(db_path)
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "ALTER TABLE personal_access_tokens ADD COLUMN prefixes_json TEXT DEFAULT NULL"
        )
        conn.execute("INSERT INTO schema_version (version) VALUES (3)")
        conn.commit()
    finally:
        conn.close()


def _get_version(db_path: str) -> int:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0]
    finally:
        conn.close()


def _get_columns(db_path: str, table: str) -> set[str]:
    conn = sqlite3.connect(db_path)
    try:
        return {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    finally:
        conn.close()


def _get_tables(db_path: str) -> set[str]:
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        return {row[0] for row in rows}
    finally:
        conn.close()


def _get_indexes(db_path: str) -> set[str]:
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        return {row[0] for row in rows}
    finally:
        conn.close()


class TestMigrateFromV1:
    """Simulate a database created at v1 (original schema, no migrations)."""

    def test_init_database_succeeds(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v1.db")
        _create_v1_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()

    def test_migrates_to_v8(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v1.db")
        _create_v1_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()
        assert _get_version(db_path) == 8

    def test_adds_ac_tables(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v1.db")
        _create_v1_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()
        tables = _get_tables(db_path)
        assert "ac_namespace_bindings" in tables
        assert "revoked_consent_refs" in tables

    def test_adds_prefixes_json(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v1.db")
        _create_v1_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()
        assert "prefixes_json" in _get_columns(db_path, "personal_access_tokens")

    def test_adds_seq_column_and_index(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v1.db")
        _create_v1_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()
        assert "seq" in _get_columns(db_path, "audit_log")
        assert "idx_audit_namespace_seq" in _get_indexes(db_path)

    def test_adds_replay_jti_table(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v1.db")
        _create_v1_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()
        assert "replay_jti" in _get_tables(db_path)


class TestMigrateFromV2:
    """Simulate a database at v2 (AC tables exist, no prefix scoping or seq)."""

    def test_init_database_succeeds(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v2.db")
        _create_v2_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()

    def test_migrates_to_v8(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v2.db")
        _create_v2_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()
        assert _get_version(db_path) == 8

    def test_adds_prefixes_json(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v2.db")
        _create_v2_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()
        assert "prefixes_json" in _get_columns(db_path, "personal_access_tokens")

    def test_adds_seq_column_and_index(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v2.db")
        _create_v2_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()
        assert "seq" in _get_columns(db_path, "audit_log")
        assert "idx_audit_namespace_seq" in _get_indexes(db_path)


class TestMigrateFromV3:
    """Simulate a database at v3 (prefix scoping exists, no seq or replay_jti).

    This is the exact state of the production DB that caused the 502.
    """

    def test_init_database_succeeds(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v3.db")
        _create_v3_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()

    def test_migrates_to_v8(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v3.db")
        _create_v3_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()
        assert _get_version(db_path) == 8

    def test_adds_seq_column_and_index(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v3.db")
        _create_v3_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()
        assert "seq" in _get_columns(db_path, "audit_log")
        assert "idx_audit_namespace_seq" in _get_indexes(db_path)

    def test_adds_replay_jti_table(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v3.db")
        _create_v3_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()
        assert "replay_jti" in _get_tables(db_path)


def _create_v4_db(db_path: str) -> None:
    """Create a database at schema version 4 (seq column + replay_jti added)."""
    _create_v3_db(db_path)
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("ALTER TABLE audit_log ADD COLUMN seq INTEGER")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_audit_namespace_seq ON audit_log(namespace_id, seq DESC)"
        )
        conn.execute("""
            CREATE TABLE IF NOT EXISTS replay_jti (
                jti TEXT PRIMARY KEY,
                expires_at REAL NOT NULL
            )
        """)
        conn.execute("INSERT INTO schema_version (version) VALUES (4)")
        conn.commit()
    finally:
        conn.close()


class TestMigrateFromV4:
    """Simulate a database at v4 (no provenance columns on memory_entries)."""

    def test_init_database_succeeds(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v4.db")
        _create_v4_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()

    def test_migrates_to_v8(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v4.db")
        _create_v4_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()
        assert _get_version(db_path) == 8

    def test_adds_provenance_columns(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v4.db")
        _create_v4_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()
        cols = _get_columns(db_path, "memory_entries")
        assert "created_by_jti" in cols
        assert "last_modified_by_jti" in cols

    def test_existing_entries_have_null_provenance(self, tmp_path, monkeypatch):
        """Pre-existing memory entries should have NULL provenance after migration."""
        db_path = str(tmp_path / "v4_data.db")
        _create_v4_db(db_path)

        # Insert a memory entry before migration
        conn = sqlite3.connect(db_path)
        try:
            conn.execute(
                "INSERT INTO memory_entries (id, namespace_id, key, value_json, revision, size_bytes) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ("mem_old", "ns_test", "test/old", '{"v":1}', 1, 7),
            )
            conn.commit()
        finally:
            conn.close()

        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()

        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            row = conn.execute(
                "SELECT created_by_jti, last_modified_by_jti FROM memory_entries WHERE id = ?",
                ("mem_old",),
            ).fetchone()
            assert row["created_by_jti"] is None
            assert row["last_modified_by_jti"] is None
        finally:
            conn.close()


def _create_v5_db(db_path: str) -> None:
    """Create a database at schema version 5 (provenance columns added, old FTS5)."""
    _create_v4_db(db_path)
    conn = sqlite3.connect(db_path)
    try:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(memory_entries)").fetchall()}
        if "created_by_jti" not in columns:
            conn.execute("ALTER TABLE memory_entries ADD COLUMN created_by_jti TEXT DEFAULT NULL")
        if "last_modified_by_jti" not in columns:
            conn.execute(
                "ALTER TABLE memory_entries ADD COLUMN last_modified_by_jti TEXT DEFAULT NULL"
            )
        conn.execute("INSERT INTO schema_version (version) VALUES (5)")
        conn.commit()
    finally:
        conn.close()


class TestMigrateFromV5:
    """Simulate a database at v5 (old FTS5 without namespace_id)."""

    def test_init_database_succeeds(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v5.db")
        _create_v5_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()

    def test_migrates_to_v8(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v5.db")
        _create_v5_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()
        assert _get_version(db_path) == 8

    def test_fts5_rebuilt_with_existing_data(self, tmp_path, monkeypatch):
        """V6 migration rebuilds FTS index; existing documents remain searchable."""
        db_path = str(tmp_path / "v5_data.db")
        _create_v5_db(db_path)

        # Insert a memory entry + old FTS row (without namespace_id)
        conn = sqlite3.connect(db_path)
        try:
            conn.execute(
                "INSERT INTO memory_entries "
                "(id, namespace_id, key, value_json, revision, size_bytes) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ("mem_fts", "ns_test", "test/searchable", '{"content":"zebra data"}', 1, 20),
            )
            rowid = conn.execute(
                "SELECT rowid FROM memory_entries WHERE id = 'mem_fts'"
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO memory_fts(rowid, key, value_text, metadata_text) VALUES(?, ?, ?, ?)",
                (rowid, "test/searchable", "content zebra data", ""),
            )
            conn.commit()
        finally:
            conn.close()

        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()

        # Verify the FTS index was rebuilt and data is searchable
        from human_memory.services.memory_service import search

        results = search("ns_test", "zebra")
        assert results["total_results"] == 1
        assert results["results"][0]["key"] == "test/searchable"


def _create_v6_db(db_path: str) -> None:
    """Create a database at schema version 6 (FTS5 rebuilt with namespace_id UNINDEXED)."""
    _create_v5_db(db_path)
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("DROP TABLE IF EXISTS memory_fts")
        conn.execute("""
            CREATE VIRTUAL TABLE memory_fts USING fts5(
                key, value_text, metadata_text, namespace_id UNINDEXED
            )
        """)
        conn.execute("INSERT INTO schema_version (version) VALUES (6)")
        conn.commit()
    finally:
        conn.close()


class TestMigrateFromV6:
    """Simulate a database at v6 (no account_type column, email is NOT NULL)."""

    def test_init_database_succeeds(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v6.db")
        _create_v6_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()

    def test_migrates_to_v8(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v6.db")
        _create_v6_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()
        assert _get_version(db_path) == 8

    def test_adds_account_type_column(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v6.db")
        _create_v6_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()
        assert "account_type" in _get_columns(db_path, "accounts")

    def test_existing_accounts_become_direct(self, tmp_path, monkeypatch):
        """Pre-existing accounts should have account_type='direct' after migration."""
        db_path = str(tmp_path / "v6_data.db")
        _create_v6_db(db_path)

        # Insert an account before migration
        conn = sqlite3.connect(db_path)
        try:
            conn.execute(
                "INSERT INTO accounts (id, email, namespace_id) VALUES (?, ?, ?)",
                ("hm_old", "test@example.com", "ns_old"),
            )
            conn.commit()
        finally:
            conn.close()

        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()

        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            row = conn.execute(
                "SELECT account_type FROM accounts WHERE id = ?", ("hm_old",)
            ).fetchone()
            assert row["account_type"] == "direct"
        finally:
            conn.close()

    def test_migrates_with_fk_referencing_data(self, tmp_path, monkeypatch):
        """v6→v7 must succeed when accounts has PATs and sessions referencing it.

        This is the exact scenario that broke production: DROP TABLE accounts
        fails with FOREIGN KEY constraint when child rows exist in
        personal_access_tokens and sessions. PRAGMA foreign_keys=OFF is a
        no-op inside a transaction, so it must be set before BEGIN.
        """
        db_path = str(tmp_path / "v6_fk.db")
        _create_v6_db(db_path)

        conn = sqlite3.connect(db_path)
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            # Insert account
            conn.execute(
                "INSERT INTO accounts (id, email, namespace_id) VALUES (?, ?, ?)",
                ("hm_fk", "fk@example.com", "ns_fk"),
            )
            # Insert PAT referencing account (FK child row)
            conn.execute(
                "INSERT INTO personal_access_tokens "
                "(jti, account_id, name, scopes_json, created_at, expires_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    "pat_fk",
                    "hm_fk",
                    "test-token",
                    '["memory:store"]',
                    "2026-01-01T00:00:00Z",
                    "2027-01-01T00:00:00Z",
                ),
            )
            # Insert session referencing account (FK child row)
            conn.execute(
                "INSERT INTO sessions (id, account_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                ("sess_fk", "hm_fk", "2026-01-01T00:00:00Z", "2027-01-01T00:00:00Z"),
            )
            conn.commit()
        finally:
            conn.close()

        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()

        # Verify migration succeeded and data survived
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            row = conn.execute(
                "SELECT account_type FROM accounts WHERE id = ?", ("hm_fk",)
            ).fetchone()
            assert row["account_type"] == "direct"
            pat = conn.execute(
                "SELECT account_id FROM personal_access_tokens WHERE jti = ?", ("pat_fk",)
            ).fetchone()
            assert pat["account_id"] == "hm_fk"
        finally:
            conn.close()

    def test_email_nullable_after_migration(self, tmp_path, monkeypatch):
        """After v7 migration, email column should accept NULL."""
        db_path = str(tmp_path / "v6_null.db")
        _create_v6_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()

        conn = sqlite3.connect(db_path)
        try:
            # This should succeed — email is now nullable
            conn.execute(
                "INSERT INTO accounts (id, email, namespace_id, account_type) VALUES (?, ?, ?, ?)",
                ("hm_brokered", None, "ns_brokered", "ac_brokered"),
            )
            conn.commit()
        finally:
            conn.close()


def _create_v7_db(db_path: str) -> None:
    """Create a database at schema version 7 (brokered accounts, no token_jti index)."""
    _create_v6_db(db_path)
    conn = sqlite3.connect(db_path)
    try:
        # Recreate accounts table with nullable email + account_type
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute("""
            CREATE TABLE accounts_new (
                id TEXT PRIMARY KEY,
                email TEXT UNIQUE,
                namespace_id TEXT NOT NULL UNIQUE,
                account_type TEXT NOT NULL DEFAULT 'direct',
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
            )
        """)
        conn.execute("""
            INSERT INTO accounts_new (id, email, namespace_id, account_type, created_at)
            SELECT id, email, namespace_id, 'direct', created_at FROM accounts
        """)
        conn.execute("DROP TABLE accounts")
        conn.execute("ALTER TABLE accounts_new RENAME TO accounts")
        conn.execute("CREATE INDEX idx_accounts_email ON accounts(email)")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("INSERT INTO schema_version (version) VALUES (7)")
        conn.commit()
    finally:
        conn.close()


class TestMigrateFromV7:
    """Simulate a database at v7 (no idx_audit_token_jti index)."""

    def test_init_database_succeeds(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v7.db")
        _create_v7_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()

    def test_migrates_to_v8(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v7.db")
        _create_v7_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()
        assert _get_version(db_path) == 8

    def test_adds_token_jti_index(self, tmp_path, monkeypatch):
        db_path = str(tmp_path / "v7.db")
        _create_v7_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()
        assert "idx_audit_token_jti" in _get_indexes(db_path)


class TestMigrateWithExistingData:
    """Verify migrations work when tables have existing data."""

    def test_seq_backfill_on_existing_audit_rows(self, tmp_path, monkeypatch):
        """The v4 migration should backfill seq for pre-existing audit rows."""
        db_path = str(tmp_path / "v3_data.db")
        _create_v3_db(db_path)

        # Insert some audit rows before migration
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            for i in range(5):
                conn.execute(
                    "INSERT INTO audit_log (id, issuer_id, operation, namespace_id, result) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (f"audit_{i}", "hm", "store", "ns_test", "success"),
                )
            conn.commit()
        finally:
            conn.close()

        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()

        # Verify seq was backfilled
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute("SELECT id, seq FROM audit_log ORDER BY seq").fetchall()
            assert len(rows) == 5
            seqs = [row["seq"] for row in rows]
            assert all(s is not None for s in seqs), "All rows should have seq backfilled"
            assert len(set(seqs)) == 5, "All seq values should be unique"
        finally:
            conn.close()

    def test_idempotent_reinit(self, tmp_path, monkeypatch):
        """Calling init_database() twice on a fully migrated DB should not fail."""
        db_path = str(tmp_path / "idem.db")
        _create_v1_db(db_path)
        monkeypatch.setattr("human_memory.database.get_database_path", lambda: Path(db_path))
        init_database()
        assert _get_version(db_path) == 8
        # Second call should be a no-op
        init_database()
        assert _get_version(db_path) == 8
