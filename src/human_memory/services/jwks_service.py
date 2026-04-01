"""JWKS fetcher and cache for AC artifact key verification."""

import json
import time
import threading

import httpx
import structlog
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from jwt.algorithms import RSAAlgorithm

from human_memory.config import settings

log = structlog.get_logger()

# Minimum interval between JWKS re-fetches (prevents fetch storms from fake kids).
_REFRESH_COOLDOWN_SECONDS = 60


class JWKSFetcher:
    """Fetches and caches RSA public keys from AC's JWKS endpoint.

    Thread-safe. Follows the same singleton pattern as SlidingWindowRateLimiter.
    """

    def __init__(self) -> None:
        self._keys: dict[str, RSAPublicKey] = {}
        self._last_fetched: float = 0.0
        self._last_refresh_attempt: float = 0.0
        self._lock = threading.Lock()

    def get_key(self, kid: str) -> RSAPublicKey | None:
        """Get the public key for a given kid, fetching from JWKS if needed.

        Returns None if the key cannot be found (unknown kid after refresh,
        or JWKS endpoint unreachable and no cached key).
        """
        with self._lock:
            # Check cache first
            if kid in self._keys:
                cache_age = time.monotonic() - self._last_fetched
                if cache_age < settings.AC_JWKS_CACHE_TTL_SECONDS:
                    return self._keys[kid]
                # Cache expired — try to refresh
                self._refresh()
                return self._keys.get(kid)

            # Unknown kid — try refresh if cooldown has elapsed
            now = time.monotonic()
            if now - self._last_refresh_attempt < _REFRESH_COOLDOWN_SECONDS:
                return None  # Cooldown active, don't fetch

            self._refresh()
            return self._keys.get(kid)

    def _refresh(self) -> None:
        """Fetch JWKS and update the key cache. Must be called under lock."""
        self._last_refresh_attempt = time.monotonic()
        try:
            resp = httpx.get(settings.AC_JWKS_URL, timeout=5.0)
            resp.raise_for_status()
            jwks = resp.json()
        except (httpx.HTTPError, ValueError, KeyError):
            log.warning("jwks_fetch_failed", url=settings.AC_JWKS_URL)
            return

        new_keys: dict[str, RSAPublicKey] = {}
        for jwk in jwks.get("keys", []):
            if jwk.get("kty") != "RSA" or jwk.get("alg") != "RS256":
                continue
            key_id = jwk.get("kid")
            if not key_id:
                continue
            try:
                public_key = RSAAlgorithm.from_jwk(json.dumps(jwk))
                if isinstance(public_key, RSAPublicKey):
                    new_keys[key_id] = public_key
            except (ValueError, KeyError):
                log.warning("jwks_key_parse_failed", kid=key_id)

        if new_keys:
            self._keys = new_keys
            self._last_fetched = time.monotonic()
            log.info("jwks_refreshed", key_count=len(new_keys))

    def _inject_key(self, kid: str, public_key: RSAPublicKey) -> None:
        """Test helper: inject a key directly, bypassing JWKS fetch."""
        with self._lock:
            self._keys[kid] = public_key
            self._last_fetched = time.monotonic()

    def _clear(self) -> None:
        """Test helper: reset all state."""
        with self._lock:
            self._keys.clear()
            self._last_fetched = 0.0
            self._last_refresh_attempt = 0.0


# Module-level singleton
jwks_fetcher = JWKSFetcher()
