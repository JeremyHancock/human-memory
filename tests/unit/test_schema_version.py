"""Unit tests for schema versioning and migration system."""

import sqlite3

import pytest


class TestSchemaVersion:
    """Test the schema_version table and migration runner."""

    def test_fresh_db_gets_version_1(self):
        """A freshly initialized database should have schema version 1."""
        from human_memory.database import get_connection
        conn = get_connection()
        try:
            row = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
            assert row[0] == 1
        finally:
            conn.close()

    def test_schema_version_has_applied_at(self):
        """Version 1 row should have an applied_at timestamp."""
        from human_memory.database import get_connection
        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT applied_at FROM schema_version WHERE version = 1"
            ).fetchone()
            assert row is not None
            assert row[0] is not None
            assert "T" in row[0]  # ISO format
        finally:
            conn.close()

    def test_reinit_is_idempotent(self):
        """Calling init_database() again doesn't duplicate the version row."""
        from human_memory.database import init_database, get_connection
        init_database()  # Second call
        conn = get_connection()
        try:
            rows = conn.execute("SELECT COUNT(*) FROM schema_version").fetchone()
            assert rows[0] == 1
        finally:
            conn.close()

    def test_migration_runs_in_order(self, monkeypatch):
        """Migrations with version > current are executed in order."""
        import human_memory.database as db_module

        call_log = []

        def fake_migrate_v2(conn):
            call_log.append(2)
            conn.execute(
                "CREATE TABLE IF NOT EXISTS _test_v2 (id INTEGER PRIMARY KEY)"
            )

        def fake_migrate_v3(conn):
            call_log.append(3)
            conn.execute(
                "CREATE TABLE IF NOT EXISTS _test_v3 (id INTEGER PRIMARY KEY)"
            )

        monkeypatch.setattr(db_module, "MIGRATIONS", [
            (2, "Test migration v2", fake_migrate_v2),
            (3, "Test migration v3", fake_migrate_v3),
        ])

        db_path = db_module.get_database_path()
        db_module._run_migrations(db_path)
        assert call_log == [2, 3]

        # Verify versions were recorded
        conn = db_module.get_connection()
        try:
            rows = conn.execute(
                "SELECT version FROM schema_version ORDER BY version"
            ).fetchall()
            versions = [r[0] for r in rows]
            assert versions == [1, 2, 3]

            # Verify tables were created
            tables = conn.execute(
                "SELECT name FROM sqlite_master WHERE name LIKE '_test_v%'"
            ).fetchall()
            table_names = {t[0] for t in tables}
            assert "_test_v2" in table_names
            assert "_test_v3" in table_names
        finally:
            conn.close()

    def test_migration_failure_rolls_back(self, monkeypatch):
        """A failed migration rolls back and doesn't record the version."""
        import human_memory.database as db_module

        def failing_migrate(conn):
            conn.execute(
                "CREATE TABLE _test_fail (id INTEGER PRIMARY KEY)"
            )
            raise RuntimeError("Simulated migration failure")

        monkeypatch.setattr(db_module, "MIGRATIONS", [
            (2, "Failing migration", failing_migrate),
        ])

        db_path = db_module.get_database_path()
        with pytest.raises(RuntimeError, match="Simulated migration failure"):
            db_module._run_migrations(db_path)

        # Version should still be 1
        conn = db_module.get_connection()
        try:
            row = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
            assert row[0] == 1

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

        def should_not_run(conn):
            call_log.append("ran")

        monkeypatch.setattr(db_module, "MIGRATIONS", [
            (1, "Should be skipped — already at v1", should_not_run),
        ])

        db_path = db_module.get_database_path()
        db_module._run_migrations(db_path)
        assert call_log == []

    def test_pre_versioning_db_gets_baseline(self, tmp_path, monkeypatch):
        """A DB with tables but no schema_version gets version 1 on init."""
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

        # init_database should add schema_version and seed v1
        db_module.init_database()

        conn = sqlite3.connect(str(db_path))
        try:
            row = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
            assert row[0] == 1
        finally:
            conn.close()
