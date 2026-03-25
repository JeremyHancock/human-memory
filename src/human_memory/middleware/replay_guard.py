"""JTI replay detection for AC artifact JWTs.

In-memory store with 60-second TTL. Thread-safe via Lock.
Same singleton pattern as SlidingWindowRateLimiter.

Limitation: per-process only (doesn't survive restart, doesn't work across
multiple processes). Acceptable for single-process deployment.
"""

import time
import threading


class ReplayGuard:
    """Prevents replay of artifact JWTs by tracking seen JTI values."""

    _TTL_SECONDS = 60
    _PRUNE_INTERVAL = 100  # Prune every N calls

    def __init__(self) -> None:
        self._seen: dict[str, float] = {}
        self._lock = threading.Lock()
        self._call_count = 0

    def check_and_record(self, jti: str) -> bool:
        """Check if a JTI is new. Returns True if allowed, False if replay.

        Atomically checks and records the JTI under lock.
        """
        now = time.monotonic()
        with self._lock:
            self._call_count += 1
            if self._call_count % self._PRUNE_INTERVAL == 0:
                self._prune(now)

            if jti in self._seen:
                recorded_at = self._seen[jti]
                if now - recorded_at < self._TTL_SECONDS:
                    return False  # Replay detected
                # Entry expired — allow reuse
            self._seen[jti] = now
            return True

    def _prune(self, now: float) -> None:
        """Remove entries older than TTL. Called under lock."""
        cutoff = now - self._TTL_SECONDS
        expired = [k for k, v in self._seen.items() if v < cutoff]
        for k in expired:
            del self._seen[k]

    def _clear(self) -> None:
        """Test helper: reset all state."""
        with self._lock:
            self._seen.clear()
            self._call_count = 0


# Module-level singleton
replay_guard = ReplayGuard()
