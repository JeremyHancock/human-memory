"""Tests for JWKS fetcher and cache."""

import json
import time
from unittest.mock import patch, MagicMock

import httpx

from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from human_memory.services.jwks_service import JWKSFetcher


def _make_rsa_keypair():
    """Generate a test RSA keypair and return (private_key, public_key, jwk_dict)."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()
    jwk_json = RSAAlgorithm.to_jwk(public_key)
    jwk_dict = json.loads(jwk_json)
    return private_key, public_key, jwk_dict


def _make_jwks_response(entries):
    """Build a JWKS response dict from a list of (kid, jwk_dict) tuples."""
    keys = []
    for kid, jwk_dict in entries:
        jwk = {**jwk_dict, "kid": kid, "alg": "RS256", "use": "sig"}
        keys.append(jwk)
    return {"keys": keys}


class TestJWKSFetcher:
    def test_inject_key_and_retrieve(self):
        """_inject_key makes the key available via get_key."""
        fetcher = JWKSFetcher()
        _, pub, _ = _make_rsa_keypair()
        fetcher._inject_key("art_test001", pub)  # pylint: disable=protected-access
        result = fetcher.get_key("art_test001")
        assert result is not None

    def test_unknown_kid_returns_none_without_fetch(self):
        """Unknown kid with no JWKS URL configured returns None."""
        fetcher = JWKSFetcher()
        with patch("human_memory.services.jwks_service.httpx.get") as mock_get:
            mock_get.side_effect = Exception("should not be called in cooldown")
            # First call triggers fetch attempt (cooldown not active yet)
            fetcher._last_refresh_attempt = time.monotonic()  # pylint: disable=protected-access
            result = fetcher.get_key("art_unknown")
            assert result is None
            mock_get.assert_not_called()

    def test_cache_miss_triggers_fetch(self):
        """An unknown kid triggers a JWKS fetch when cooldown has elapsed."""
        fetcher = JWKSFetcher()
        _, _pub, jwk_dict = _make_rsa_keypair()
        jwks = _make_jwks_response([("art_fetched", jwk_dict)])

        mock_resp = MagicMock()
        mock_resp.json.return_value = jwks
        mock_resp.raise_for_status = MagicMock()

        with patch("human_memory.services.jwks_service.httpx.get", return_value=mock_resp):
            result = fetcher.get_key("art_fetched")

        assert result is not None

    def test_cache_hit_does_not_fetch(self):
        """A cached key within TTL does not trigger a fetch."""
        fetcher = JWKSFetcher()
        _, pub, _ = _make_rsa_keypair()
        fetcher._inject_key("art_cached", pub)  # pylint: disable=protected-access

        with patch("human_memory.services.jwks_service.httpx.get") as mock_get:
            result = fetcher.get_key("art_cached")
            assert result is not None
            mock_get.assert_not_called()

    def test_cooldown_prevents_rapid_refetch(self):
        """Multiple unknown kid lookups within 60s don't trigger multiple fetches."""
        fetcher = JWKSFetcher()
        call_count = 0

        def mock_get(*_args, **_kwargs):
            nonlocal call_count
            call_count += 1
            resp = MagicMock()
            resp.json.return_value = {"keys": []}
            resp.raise_for_status = MagicMock()
            return resp

        with patch("human_memory.services.jwks_service.httpx.get", side_effect=mock_get):
            fetcher.get_key("art_fake1")
            fetcher.get_key("art_fake2")
            fetcher.get_key("art_fake3")

        assert call_count == 1  # Only one fetch despite three misses

    def test_fetch_failure_returns_none(self):
        """JWKS fetch failure returns None gracefully."""
        fetcher = JWKSFetcher()
        with patch(
            "human_memory.services.jwks_service.httpx.get",
            side_effect=httpx.ConnectError("network error"),
        ):
            result = fetcher.get_key("art_offline")
            assert result is None

    def test_only_rsa_rs256_keys_loaded(self):
        """Only keys with kty=RSA and alg=RS256 are loaded from JWKS."""
        fetcher = JWKSFetcher()
        _, _, good_jwk = _make_rsa_keypair()

        jwks = {
            "keys": [
                {**good_jwk, "kid": "art_good", "alg": "RS256", "use": "sig"},
                {**good_jwk, "kid": "bad_alg", "alg": "ES256", "use": "sig"},
                {"kty": "EC", "kid": "bad_kty", "alg": "RS256"},
            ]
        }

        mock_resp = MagicMock()
        mock_resp.json.return_value = jwks
        mock_resp.raise_for_status = MagicMock()

        with patch("human_memory.services.jwks_service.httpx.get", return_value=mock_resp):
            good = fetcher.get_key("art_good")
            bad_alg = fetcher.get_key("bad_alg")

        assert good is not None
        assert bad_alg is None

    def test_clear_resets_state(self):
        """_clear removes all cached keys and resets timestamps."""
        fetcher = JWKSFetcher()
        _, pub, _ = _make_rsa_keypair()
        fetcher._inject_key("art_clear", pub)  # pylint: disable=protected-access
        assert fetcher.get_key("art_clear") is not None

        fetcher._clear()  # pylint: disable=protected-access
        # After clear, cooldown is reset so it would try to fetch — mock it
        with patch(
            "human_memory.services.jwks_service.httpx.get",
            side_effect=httpx.ConnectError("no fetch"),
        ):
            result = fetcher.get_key("art_clear")
            assert result is None
