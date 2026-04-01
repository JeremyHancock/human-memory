"""Tests for JTI replay guard."""

import time
import threading
from unittest.mock import patch

from human_memory.middleware.replay_guard import ReplayGuard


class TestReplayGuard:
    def test_first_jti_allowed(self):
        guard = ReplayGuard()
        assert guard.check_and_record("jti_001") is True

    def test_duplicate_jti_rejected(self):
        guard = ReplayGuard()
        guard.check_and_record("jti_dup")
        assert guard.check_and_record("jti_dup") is False

    def test_different_jtis_allowed(self):
        guard = ReplayGuard()
        assert guard.check_and_record("jti_a") is True
        assert guard.check_and_record("jti_b") is True

    def test_expired_jti_reallowed(self):
        guard = ReplayGuard()
        guard.check_and_record("jti_exp")

        # Simulate time passing beyond TTL (both monotonic and wall clock)
        future_mono = time.monotonic() + 61
        future_wall = time.time() + 61
        with (
            patch.object(time, "monotonic", return_value=future_mono),
            patch.object(time, "time", return_value=future_wall),
        ):
            assert guard.check_and_record("jti_exp") is True

    def test_prune_removes_expired_entries(self):
        guard = ReplayGuard()
        guard._PRUNE_INTERVAL = 1  # pylint: disable=protected-access

        guard.check_and_record("jti_old")
        # Manually age the entry
        for k in guard._seen:  # pylint: disable=protected-access
            guard._seen[k] = time.monotonic() - 100  # pylint: disable=protected-access

        # Next call triggers prune and should succeed
        assert guard.check_and_record("jti_new") is True
        assert "jti_old" not in guard._seen  # pylint: disable=protected-access

    def test_thread_safety(self):
        guard = ReplayGuard()
        results = []

        def try_record(jti):
            result = guard.check_and_record(jti)
            results.append(result)

        threads = [threading.Thread(target=try_record, args=("jti_race",)) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        # Exactly one should succeed, rest should be rejected
        assert results.count(True) == 1
        assert results.count(False) == 9

    def test_clear_resets_state(self):
        guard = ReplayGuard()
        guard.check_and_record("jti_clear")
        assert guard.check_and_record("jti_clear") is False

        guard._clear()  # pylint: disable=protected-access
        assert guard.check_and_record("jti_clear") is True


class TestReplayGuardPersistence:
    """Tests for SQLite-backed replay guard persistence."""

    def test_jti_persisted_to_db(self):
        """check_and_record writes to replay_jti table."""
        from human_memory.database import get_connection

        guard = ReplayGuard()
        guard.check_and_record("jti_persist_1")

        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT jti, expires_at FROM replay_jti WHERE jti = ?",
                ("jti_persist_1",),
            ).fetchone()
            assert row is not None
            assert row["jti"] == "jti_persist_1"
            assert row["expires_at"] > time.time()
        finally:
            conn.close()

    def test_jti_survives_restart(self):
        """A new ReplayGuard instance detects JTIs persisted by a previous instance."""
        guard1 = ReplayGuard()
        guard1.check_and_record("jti_restart")

        # Simulate restart: new instance with empty in-memory cache
        guard2 = ReplayGuard()
        assert guard2.check_and_record("jti_restart") is False

    def test_expired_db_entry_allows_reuse(self):
        """An expired DB entry should allow the JTI to be reused."""
        from human_memory.database import get_connection

        # Insert an already-expired entry directly
        conn = get_connection()
        try:
            conn.execute(
                "INSERT INTO replay_jti (jti, expires_at) VALUES (?, ?)",
                ("jti_old_db", time.time() - 10),
            )
            conn.commit()
        finally:
            conn.close()

        guard = ReplayGuard()
        assert guard.check_and_record("jti_old_db") is True

    def test_cleanup_expired_removes_old_entries(self):
        """cleanup_expired removes entries past their expiry."""
        from human_memory.database import get_connection

        conn = get_connection()
        try:
            conn.execute(
                "INSERT INTO replay_jti (jti, expires_at) VALUES (?, ?)",
                ("jti_cleanup", time.time() - 10),
            )
            conn.execute(
                "INSERT INTO replay_jti (jti, expires_at) VALUES (?, ?)",
                ("jti_fresh", time.time() + 60),
            )
            conn.commit()
        finally:
            conn.close()

        guard = ReplayGuard()
        removed = guard.cleanup_expired()
        assert removed >= 1

        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT jti FROM replay_jti WHERE jti = ?", ("jti_cleanup",)
            ).fetchone()
            assert row is None  # Expired entry removed

            row = conn.execute(
                "SELECT jti FROM replay_jti WHERE jti = ?", ("jti_fresh",)
            ).fetchone()
            assert row is not None  # Fresh entry kept
        finally:
            conn.close()

    def test_clear_also_clears_db(self):
        """_clear() removes entries from both memory and DB."""
        from human_memory.database import get_connection

        guard = ReplayGuard()
        guard.check_and_record("jti_clear_db")

        guard._clear()  # pylint: disable=protected-access

        conn = get_connection()
        try:
            row = conn.execute(
                "SELECT jti FROM replay_jti WHERE jti = ?", ("jti_clear_db",)
            ).fetchone()
            assert row is None
        finally:
            conn.close()
