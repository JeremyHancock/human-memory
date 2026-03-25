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

        # Simulate time passing beyond TTL
        with patch.object(time, "monotonic", return_value=time.monotonic() + 61):
            assert guard.check_and_record("jti_exp") is True

    def test_prune_removes_expired_entries(self):
        guard = ReplayGuard()
        guard._PRUNE_INTERVAL = 1  # Prune on every call for testing

        guard.check_and_record("jti_old")
        # Manually age the entry
        for k in guard._seen:
            guard._seen[k] = time.monotonic() - 100

        # Next call triggers prune and should succeed
        assert guard.check_and_record("jti_new") is True
        assert "jti_old" not in guard._seen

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

        guard._clear()
        assert guard.check_and_record("jti_clear") is True
