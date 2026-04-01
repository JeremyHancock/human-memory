"""JTI replay detection for AC artifact JWTs.

In-memory store with 60-second TTL, backed by SQLite for crash persistence.
Thread-safe via Lock. Same singleton pattern as SlidingWindowRateLimiter.
"""

import sqlite3
import time
import threading
import structlog

from human_memory.database import get_connection

log = structlog.get_logger()


class ReplayGuard:
    """Prevents replay of artifact JWTs by tracking seen JTI values.

    Fast path: in-memory dict. Slow path: SQLite replay_jti table (survives restart).
    """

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
        wall_now = time.time()
        with self._lock:
            self._call_count += 1
            if self._call_count % self._PRUNE_INTERVAL == 0:
                self._prune(now)

            # Fast path: check in-memory cache
            if jti in self._seen:
                recorded_at = self._seen[jti]
                if now - recorded_at < self._TTL_SECONDS:
                    return False  # Replay detected
                # Entry expired — allow reuse

            # Slow path: check DB (survives restart)
            try:
                conn = get_connection()
                try:
                    row = conn.execute(
                        "SELECT expires_at FROM replay_jti WHERE jti = ?",
                        (jti,),
                    ).fetchone()
                    if row and row["expires_at"] > wall_now:
                        # Found unexpired entry in DB — replay
                        self._seen[jti] = now
                        return False
                    # Record in DB
                    conn.execute(
                        "INSERT OR REPLACE INTO replay_jti (jti, expires_at) VALUES (?, ?)",
                        (jti, wall_now + self._TTL_SECONDS),
                    )
                    conn.commit()
                finally:
                    conn.close()
            except sqlite3.Error:
                log.warning("replay_guard_db_error", jti=jti)
                # Fall through to in-memory only if DB unavailable

            self._seen[jti] = now
            return True

    def _prune(self, now: float) -> None:
        """Remove entries older than TTL. Called under lock."""
        cutoff = now - self._TTL_SECONDS
        expired = [k for k, v in self._seen.items() if v < cutoff]
        for k in expired:
            del self._seen[k]

    def cleanup_expired(self) -> int:
        """Remove expired entries from the replay_jti table. Returns count removed."""
        try:
            conn = get_connection()
            try:
                cursor = conn.execute(
                    "DELETE FROM replay_jti WHERE expires_at < ?",
                    (time.time(),),
                )
                conn.commit()
                return cursor.rowcount
            finally:
                conn.close()
        except sqlite3.Error:
            log.warning("replay_guard_cleanup_error")
            return 0

    def _clear(self) -> None:
        """Test helper: reset all state (memory + DB)."""
        with self._lock:
            self._seen.clear()
            self._call_count = 0
        try:
            conn = get_connection()
            try:
                conn.execute("DELETE FROM replay_jti")
                conn.commit()
            finally:
                conn.close()
        except sqlite3.Error:
            pass


# Module-level singleton
replay_guard = ReplayGuard()
