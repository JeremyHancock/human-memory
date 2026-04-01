"""Tests for token service: PAT creation, validation, revocation."""

import jwt as pyjwt
import pytest

from human_memory.services.token_service import (
    create_pat,
    list_pats_for_account,
    revoke_token,
    validate_token,
)


class TestCreatePAT:
    def test_creates_valid_jwt(self, test_account):
        token_str, jti, expires_at = create_pat(
            account_id=test_account["id"],
            namespace_id=test_account["namespace_id"],
            scopes=["memory:store"],
            name="test",
        )
        assert token_str.count(".") == 2  # JWT has 3 parts
        assert jti.startswith("pat_")
        assert expires_at.endswith("Z")

    def test_scopes_sorted(self, test_account):
        token_str, _, _ = create_pat(
            account_id=test_account["id"],
            namespace_id=test_account["namespace_id"],
            scopes=["memory:list", "memory:store", "memory:retrieve"],
            name="test",
        )
        claims = validate_token(token_str)
        assert claims.scopes == ["memory:list", "memory:retrieve", "memory:store"]

    def test_invalid_scope_rejected(self, test_account):
        with pytest.raises(ValueError, match="Invalid scopes"):
            create_pat(
                account_id=test_account["id"],
                namespace_id=test_account["namespace_id"],
                scopes=["memory:delete"],
                name="test",
            )

    def test_empty_scopes_rejected(self, test_account):
        with pytest.raises(ValueError, match="At least one scope"):
            create_pat(
                account_id=test_account["id"],
                namespace_id=test_account["namespace_id"],
                scopes=[],
                name="test",
            )

    def test_ttl_out_of_range(self, test_account):
        with pytest.raises(ValueError):
            create_pat(
                account_id=test_account["id"],
                namespace_id=test_account["namespace_id"],
                scopes=["memory:store"],
                name="test",
                expires_in_days=0,
            )

    def test_kid_header_present(self, test_account):
        """PAT JWTs include a kid header for future key rotation."""
        token_str, _, _ = create_pat(
            account_id=test_account["id"],
            namespace_id=test_account["namespace_id"],
            scopes=["memory:store"],
            name="kid-test",
        )
        header = pyjwt.get_unverified_header(token_str)
        assert header["kid"] == "hmk-1"
        assert header["alg"] == "RS256"

    def test_pat_stored_in_db(self, test_account):
        _, jti, _ = create_pat(
            account_id=test_account["id"],
            namespace_id=test_account["namespace_id"],
            scopes=["memory:store"],
            name="my-token",
        )
        pats = list_pats_for_account(test_account["id"])
        assert any(p["jti"] == jti for p in pats)
        pat = next(p for p in pats if p["jti"] == jti)
        assert pat["name"] == "my-token"


class TestValidateToken:
    def test_valid_token(self, test_pat):
        token_str, jti, account = test_pat
        claims = validate_token(token_str)
        assert claims.iss == "human-memory"
        assert claims.sub == account["namespace_id"]
        assert claims.jti == jti
        assert "memory:store" in claims.scopes

    def test_invalid_token_rejected(self):
        with pytest.raises(pyjwt.InvalidTokenError):
            validate_token("not.a.jwt")

    def test_tampered_token_rejected(self, test_pat):
        token_str, _, _ = test_pat
        # Corrupt the middle of the signature to reliably invalidate it
        parts = token_str.rsplit(".", 1)
        sig = parts[1]
        mid = len(sig) // 2
        flipped = sig[mid].swapcase() if sig[mid].isalpha() else ("A" if sig[mid] != "A" else "B")
        tampered = parts[0] + "." + sig[:mid] + flipped + sig[mid + 1 :]
        with pytest.raises(pyjwt.InvalidTokenError):
            validate_token(tampered)

    def test_updates_last_used(self, test_pat):
        from human_memory.services.token_service import flush_last_used

        token_str, jti, account = test_pat
        validate_token(token_str)
        flush_last_used()  # Flush the batched buffer
        pats = list_pats_for_account(account["id"])
        pat = next(p for p in pats if p["jti"] == jti)
        assert pat["last_used_at"] is not None


class TestRevokeToken:
    def test_revoked_token_rejected(self, test_pat):
        token_str, jti, account = test_pat
        # Validate first (should work)
        claims = validate_token(token_str)
        assert claims.jti == jti

        # Revoke
        pats = list_pats_for_account(account["id"])
        pat = next(p for p in pats if p["jti"] == jti)
        revoke_token(jti, pat["expires_at"])

        # Should now fail
        with pytest.raises(pyjwt.InvalidTokenError, match="revoked"):
            validate_token(token_str)

    def test_revoked_removed_from_pat_list(self, test_pat):
        _, jti, account = test_pat
        pats_before = list_pats_for_account(account["id"])
        assert any(p["jti"] == jti for p in pats_before)

        revoke_token(jti, "2099-01-01T00:00:00Z")

        pats_after = list_pats_for_account(account["id"])
        assert not any(p["jti"] == jti for p in pats_after)


class TestPATPrefixes:
    def test_create_with_prefixes(self, test_account):
        token_str, _jti, _ = create_pat(
            account_id=test_account["id"],
            namespace_id=test_account["namespace_id"],
            scopes=["memory:store"],
            name="prefixed",
            prefixes=["travel/", "work/"],
        )
        claims = validate_token(token_str)
        assert claims.prefixes == ["travel/", "work/"]

    def test_create_without_prefixes(self, test_account):
        token_str, _, _ = create_pat(
            account_id=test_account["id"],
            namespace_id=test_account["namespace_id"],
            scopes=["memory:store"],
            name="unprefixed",
        )
        claims = validate_token(token_str)
        assert claims.prefixes is None

    def test_validate_old_token_without_prefixes(self, test_pat):
        token_str, _, _ = test_pat
        claims = validate_token(token_str)
        assert claims.prefixes is None

    def test_invalid_prefix_no_trailing_slash(self, test_account):
        with pytest.raises(ValueError, match="end with '/'"):
            create_pat(
                account_id=test_account["id"],
                namespace_id=test_account["namespace_id"],
                scopes=["memory:store"],
                name="bad",
                prefixes=["travel"],
            )

    def test_invalid_prefix_empty_list(self, test_account):
        with pytest.raises(ValueError, match="non-empty list"):
            create_pat(
                account_id=test_account["id"],
                namespace_id=test_account["namespace_id"],
                scopes=["memory:store"],
                name="bad",
                prefixes=[],
            )

    def test_invalid_prefix_too_many(self, test_account):
        with pytest.raises(ValueError, match="Maximum 20"):
            create_pat(
                account_id=test_account["id"],
                namespace_id=test_account["namespace_id"],
                scopes=["memory:store"],
                name="bad",
                prefixes=[f"p{i}/" for i in range(21)],
            )

    def test_invalid_prefix_bad_chars(self, test_account):
        with pytest.raises(ValueError, match="Invalid prefix"):
            create_pat(
                account_id=test_account["id"],
                namespace_id=test_account["namespace_id"],
                scopes=["memory:store"],
                name="bad",
                prefixes=["Travel/"],  # uppercase
            )

    def test_prefixes_in_pat_list(self, test_account):
        create_pat(
            account_id=test_account["id"],
            namespace_id=test_account["namespace_id"],
            scopes=["memory:store"],
            name="listed",
            prefixes=["travel/"],
        )
        pats = list_pats_for_account(test_account["id"])
        pat = next(p for p in pats if p["name"] == "listed")
        assert pat["prefixes"] == ["travel/"]

    def test_prefixes_sorted_in_jwt(self, test_account):
        token_str, _, _ = create_pat(
            account_id=test_account["id"],
            namespace_id=test_account["namespace_id"],
            scopes=["memory:store"],
            name="sorted",
            prefixes=["work/", "travel/"],
        )
        claims = validate_token(token_str)
        assert claims.prefixes == ["travel/", "work/"]
