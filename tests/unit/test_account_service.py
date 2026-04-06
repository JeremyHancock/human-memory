"""Tests for account creation, magic links, and sessions."""

import pytest

from human_memory.services.account_service import (
    create_account,
    create_session,
    delete_session,
    generate_magic_link_token,
    get_account_by_email,
    get_account_by_id,
    normalize_email,
    validate_session,
    verify_magic_link_token,
)


class TestNormalizeEmail:
    def test_lowercase(self):
        assert normalize_email("User@Example.COM") == "user@example.com"

    def test_strip_whitespace(self):
        assert normalize_email("  user@example.com  ") == "user@example.com"


class TestCreateAccount:
    def test_creates_account(self):
        acct = create_account("new@example.com")
        assert acct["id"].startswith("hm_")
        assert acct["namespace_id"].startswith("ns_")
        assert acct["email"] == "new@example.com"

    def test_duplicate_email_rejected(self):
        create_account("dup@example.com")
        with pytest.raises(ValueError, match="already exists"):
            create_account("dup@example.com")

    def test_email_normalized_on_create(self):
        acct = create_account("  CAPS@Example.COM  ")
        assert acct["email"] == "caps@example.com"

    def test_unique_namespace_per_account(self):
        acct1 = create_account("user1@example.com")
        acct2 = create_account("user2@example.com")
        assert acct1["namespace_id"] != acct2["namespace_id"]


class TestBrokeredAccounts:
    def test_create_brokered_account(self):
        acct = create_account(email=None, account_type="ac_brokered")
        assert acct["id"].startswith("hm_")
        assert acct["namespace_id"].startswith("ns_")
        assert acct["email"] is None
        assert acct["account_type"] == "ac_brokered"

    def test_direct_account_requires_email(self):
        with pytest.raises(ValueError, match="Email is required"):
            create_account(email=None, account_type="direct")

    def test_direct_account_has_type(self):
        acct = create_account("typed@example.com")
        assert acct["account_type"] == "direct"

    def test_brokered_account_lookup_by_id(self):
        acct = create_account(email=None, account_type="ac_brokered")
        found = get_account_by_id(acct["id"])
        assert found is not None
        assert found["account_type"] == "ac_brokered"
        assert found["email"] is None

    def test_multiple_brokered_accounts(self):
        acct1 = create_account(email=None, account_type="ac_brokered")
        acct2 = create_account(email=None, account_type="ac_brokered")
        assert acct1["namespace_id"] != acct2["namespace_id"]


class TestAccountLookup:
    def test_get_by_email(self):
        create_account("lookup@example.com")
        acct = get_account_by_email("lookup@example.com")
        assert acct is not None
        assert acct["email"] == "lookup@example.com"

    def test_get_by_email_case_insensitive(self):
        create_account("ci@example.com")
        acct = get_account_by_email("CI@EXAMPLE.COM")
        assert acct is not None

    def test_get_by_email_not_found(self):
        assert get_account_by_email("ghost@example.com") is None

    def test_get_by_id(self):
        created = create_account("byid@example.com")
        acct = get_account_by_id(created["id"])
        assert acct is not None
        assert acct["email"] == "byid@example.com"

    def test_get_by_id_not_found(self):
        assert get_account_by_id("hm_nonexistent") is None


class TestMagicLink:
    def test_generate_and_verify(self):
        token = generate_magic_link_token("magic@example.com")
        email = verify_magic_link_token(token)
        assert email == "magic@example.com"

    def test_invalid_token_returns_none(self):
        assert verify_magic_link_token("garbage") is None

    def test_tampered_token_returns_none(self):
        token = generate_magic_link_token("magic@example.com")
        tampered = token + "x"
        assert verify_magic_link_token(tampered) is None


class TestSessions:
    def test_create_and_validate(self):
        acct = create_account("sess@example.com")
        session = create_session(acct["id"])
        assert session["session_id"].startswith("sess_")

        validated = validate_session(session["session_id"])
        assert validated is not None
        assert validated["account_id"] == acct["id"]

    def test_invalid_session_returns_none(self):
        assert validate_session("sess_nonexistent") is None

    def test_delete_session(self):
        acct = create_account("del@example.com")
        session = create_session(acct["id"])
        delete_session(session["session_id"])
        assert validate_session(session["session_id"]) is None
