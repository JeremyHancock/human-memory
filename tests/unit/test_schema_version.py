"""Unit tests for schema versioning and migration system."""

import sqlite3

import pytest


class TestSchemaVersion:
    """Test the schema_version table and migration runner."""

    def test_fresh_db_gets_latest_version(self):
        """A freshly initialized database should have the latest schema version."""
        from human_memory.database import get_connection

        conn = get_connection()
        try:
            row = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
            assert row[0] == 6  # baseline 1 + migrations v2 + v3 + v4 + v5 + v6
        finally:
            conn.close()

    def test_schema_version_has_applied_at(self):
        """Version 1 row should have an applied_at timestamp."""
        from human_memory.database import get_connection

        conn = get_connection()
        try:
            row = conn.execute("SELECT applied_at FROM schema_version WHERE version = 1").fetchone()
            assert row is not None
            assert row[0] is not None
            assert "T" in row[0]  # ISO format
        finally:
            conn.close()

    def test_reinit_is_idempotent(self):
        """Calling init_database() again doesn't duplicate version rows."""
        from human_memory.database import init_database, get_connection

        init_database()  # Second call
        conn = get_connection()
        try:
            rows = conn.execute("SELECT COUNT(*) FROM schema_version").fetchone()
            assert rows[0] == 6  # baseline 1 + migrations v2 + v3 + v4 + v5 + v6
        finally:
            conn.close()

    def test_migration_runs_in_order(self, monkeypatch):
        """Migrations with version > current are executed in order."""
        import human_memory.database as db_module

        call_log = []

        # DB is already at v6 from real migrations. Add v7 and v8.
        def fake_migrate_v7(conn):
            call_log.append(7)
            conn.execute("CREATE TABLE IF NOT EXISTS _test_v7 (id INTEGER PRIMARY KEY)")

        def fake_migrate_v8(conn):
            call_log.append(8)
            conn.execute("CREATE TABLE IF NOT EXISTS _test_v8 (id INTEGER PRIMARY KEY)")

        monkeypatch.setattr(
            db_module,
            "MIGRATIONS",
            [
                *db_module.MIGRATIONS,  # keep real v2+v3+v4+v5+v6 migrations
                (7, "Test migration v7", fake_migrate_v7),
                (8, "Test migration v8", fake_migrate_v8),
            ],
        )

        db_path = db_module.get_database_path()
        db_module._run_migrations(db_path)  # pylint: disable=protected-access
        assert call_log == [7, 8]

        # Verify versions were recorded
        conn = db_module.get_connection()
        try:
            rows = conn.execute("SELECT version FROM schema_version ORDER BY version").fetchall()
            versions = [r[0] for r in rows]
            assert versions == [1, 2, 3, 4, 5, 6, 7, 8]

            # Verify tables were created
            tables = conn.execute(
                "SELECT name FROM sqlite_master WHERE name LIKE '_test_v%'"
            ).fetchall()
            table_names = {t[0] for t in tables}
            assert "_test_v7" in table_names
            assert "_test_v8" in table_names
        finally:
            conn.close()

    def test_migration_failure_rolls_back(self, monkeypatch):
        """A failed migration rolls back and doesn't record the version."""
        import human_memory.database as db_module

        def failing_migrate(conn):
            conn.execute("CREATE TABLE _test_fail (id INTEGER PRIMARY KEY)")
            raise RuntimeError("Simulated migration failure")

        # DB is already at v6. Add a failing v7 migration.
        monkeypatch.setattr(
            db_module,
            "MIGRATIONS",
            [
                *db_module.MIGRATIONS,  # keep real v2+v3+v4+v5+v6 migrations
                (7, "Failing migration", failing_migrate),
            ],
        )

        db_path = db_module.get_database_path()
        with pytest.raises(RuntimeError, match="Simulated migration failure"):
            db_module._run_migrations(db_path)  # pylint: disable=protected-access

        # Version should still be 6 (v7 rolled back)
        conn = db_module.get_connection()
        try:
            row = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
            assert row[0] == 6

            # Table from failed migration should not exist (rolled back)
            tables = conn.execute(
                "SELECT name FROM sqlite_master WHERE name = '_test_fail'"
            ).fetchall()
            assert len(tables) == 0
        finally:
            conn.close()

    def test_already_applied_migrations_are_skipped(self, monkeypatch):
        """Migrations at or below current version are not re-run."""
        import human_memory.database as db_module

        call_log = []

        def should_not_run(_conn):
            call_log.append("ran")

        monkeypatch.setattr(
            db_module,
            "MIGRATIONS",
            [
                (1, "Should be skipped — already at v1", should_not_run),
            ],
        )

        db_path = db_module.get_database_path()
        db_module._run_migrations(db_path)  # pylint: disable=protected-access
        assert call_log == []

    def test_pre_versioning_db_gets_baseline_then_migrates(self, tmp_path, monkeypatch):
        """A DB with tables but no schema_version gets baseline + all migrations."""
        from pathlib import Path
        import human_memory.database as db_module

        # Create a DB with the old schema (no schema_version table)
        db_path = tmp_path / "legacy.db"
        conn = sqlite3.connect(str(db_path))
        conn.execute("CREATE TABLE IF NOT EXISTS accounts (id TEXT PRIMARY KEY, email TEXT)")
        conn.commit()
        conn.close()

        # Point database module at this DB
        monkeypatch.setattr(db_module, "get_database_path", lambda: Path(str(db_path)))

        # init_database should add schema_version, seed v1, then run v2 migration
        db_module.init_database()

        conn = sqlite3.connect(str(db_path))
        try:
            row = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
            assert row[0] == 6  # baseline 1 + migrations v2 + v3 + v4 + v5 + v6
        finally:
            conn.close()
