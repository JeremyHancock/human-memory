"""Tests for schema migration v1 → v2 (AC integration tables)."""

from human_memory.database import get_connection


def test_migration_creates_ac_namespace_bindings():
    """Migration v2 creates the ac_namespace_bindings table."""
    conn = get_connection()
    try:
        # Table should exist after init_database() runs migrations
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='ac_namespace_bindings'"
        ).fetchone()
        assert row is not None, "ac_namespace_bindings table not created"

        # Verify columns
        cols = conn.execute("PRAGMA table_info(ac_namespace_bindings)").fetchall()
        col_names = {c["name"] for c in cols}
        assert col_names == {"ac_human_id_hash", "namespace_id", "created_at"}
    finally:
        conn.close()


def test_migration_creates_revoked_consent_refs():
    """Migration v2 creates the revoked_consent_refs table."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='revoked_consent_refs'"
        ).fetchone()
        assert row is not None, "revoked_consent_refs table not created"

        cols = conn.execute("PRAGMA table_info(revoked_consent_refs)").fetchall()
        col_names = {c["name"] for c in cols}
        assert col_names == {"consent_ref", "revoked_at"}
    finally:
        conn.close()


def test_migration_records_latest_version():
    """Schema version should be 7 after all migrations."""
    conn = get_connection()
    try:
        row = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
        assert row[0] == 8
    finally:
        conn.close()


def test_migration_v4_adds_seq_column():
    """Migration v4 adds seq column to audit_log."""
    conn = get_connection()
    try:
        cols = conn.execute("PRAGMA table_info(audit_log)").fetchall()
        col_names = {c["name"] for c in cols}
        assert "seq" in col_names
    finally:
        conn.close()


def test_migration_v4_creates_replay_jti_table():
    """Migration v4 creates the replay_jti table."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='replay_jti'"
        ).fetchone()
        assert row is not None, "replay_jti table not created"

        cols = conn.execute("PRAGMA table_info(replay_jti)").fetchall()
        col_names = {c["name"] for c in cols}
        assert col_names == {"jti", "expires_at"}
    finally:
        conn.close()


def test_migration_v4_creates_audit_seq_index():
    """Migration v4 creates the idx_audit_namespace_seq index."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name='idx_audit_namespace_seq'"
        ).fetchone()
        assert row is not None, "idx_audit_namespace_seq index not created"
    finally:
        conn.close()


def test_migration_v3_adds_prefixes_json_column():
    """Migration v3 adds prefixes_json column to personal_access_tokens."""
    conn = get_connection()
    try:
        cols = conn.execute("PRAGMA table_info(personal_access_tokens)").fetchall()
        col_names = {c["name"] for c in cols}
        assert "prefixes_json" in col_names
    finally:
        conn.close()


def test_migration_v5_adds_provenance_columns():
    """Migration v5 adds created_by_jti and last_modified_by_jti to memory_entries."""
    conn = get_connection()
    try:
        cols = conn.execute("PRAGMA table_info(memory_entries)").fetchall()
        col_names = {c["name"] for c in cols}
        assert "created_by_jti" in col_names
        assert "last_modified_by_jti" in col_names
    finally:
        conn.close()


def test_migration_v8_creates_token_jti_index():
    """Migration v8 creates the idx_audit_token_jti index."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name='idx_audit_token_jti'"
        ).fetchone()
        assert row is not None, "idx_audit_token_jti index not created"
    finally:
        conn.close()


def test_ac_namespace_bindings_insert_and_lookup():
    """Verify the binding table works for basic insert and lookup."""
    conn = get_connection()
    try:
        test_hash = "a" * 64
        test_ns = "ns_test123"
        conn.execute(
            "INSERT INTO ac_namespace_bindings (ac_human_id_hash, namespace_id) VALUES (?, ?)",
            (test_hash, test_ns),
        )
        conn.commit()

        row = conn.execute(
            "SELECT namespace_id FROM ac_namespace_bindings WHERE ac_human_id_hash = ?",
            (test_hash,),
        ).fetchone()
        assert row["namespace_id"] == test_ns
    finally:
        conn.close()


def test_ac_namespace_bindings_unique_hash():
    """ac_human_id_hash is the primary key — duplicates should fail."""
    import sqlite3
    import pytest

    conn = get_connection()
    try:
        test_hash = "b" * 64
        conn.execute(
            "INSERT INTO ac_namespace_bindings (ac_human_id_hash, namespace_id) VALUES (?, ?)",
            (test_hash, "ns_first"),
        )
        conn.commit()

        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO ac_namespace_bindings (ac_human_id_hash, namespace_id) VALUES (?, ?)",
                (test_hash, "ns_second"),
            )
    finally:
        conn.close()


def test_revoked_consent_refs_insert_and_lookup():
    """Verify the revocation table works for basic insert and lookup."""
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO revoked_consent_refs (consent_ref) VALUES (?)",
            ("pol_test123",),
        )
        conn.commit()

        row = conn.execute(
            "SELECT consent_ref FROM revoked_consent_refs WHERE consent_ref = ?",
            ("pol_test123",),
        ).fetchone()
        assert row is not None
        assert row["consent_ref"] == "pol_test123"
    finally:
        conn.close()


def test_revoked_consent_refs_idempotent():
    """INSERT OR IGNORE should not fail on duplicate consent_ref."""
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO revoked_consent_refs (consent_ref) VALUES (?)",
            ("pol_idem",),
        )
        conn.commit()

        # Second insert with OR IGNORE should succeed silently
        conn.execute(
            "INSERT OR IGNORE INTO revoked_consent_refs (consent_ref) VALUES (?)",
            ("pol_idem",),
        )
        conn.commit()

        count = conn.execute(
            "SELECT COUNT(*) FROM revoked_consent_refs WHERE consent_ref = ?",
            ("pol_idem",),
        ).fetchone()[0]
        assert count == 1
    finally:
        conn.close()
