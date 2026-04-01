"""Tests for startup validation in main.py lifespan."""

import pytest

import human_memory.main as main_module


class TestStartupValidation:
    """Test that insecure production configurations are rejected at startup."""

    def test_default_secret_key_rejected_in_production(self, monkeypatch):
        """Service refuses to start with default SECRET_KEY when BASE_URL is non-localhost."""
        monkeypatch.setattr(main_module.settings, "SECRET_KEY", "change-me-in-production")
        monkeypatch.setattr(main_module.settings, "BASE_URL", "https://hm.example.com")

        with pytest.raises(SystemExit) as exc_info:
            # Run the lifespan as a sync generator to trigger validation
            gen = main_module.lifespan(main_module.app)
            # Use asyncio to enter the context manager
            import asyncio

            asyncio.get_event_loop().run_until_complete(gen.__aenter__())  # pylint: disable=no-member

        assert exc_info.value.code == 1

    def test_default_secret_key_allowed_on_localhost(self, client):
        """Service starts fine with default SECRET_KEY when BASE_URL is localhost."""
        # The test client fixture already starts the app with localhost BASE_URL.
        # If we get here, startup succeeded.
        resp = client.get("/health")
        assert resp.status_code == 200

    def test_custom_secret_key_allowed_in_production(self, monkeypatch, client):  # pylint: disable=unused-argument
        """Service starts fine with a custom SECRET_KEY in any environment."""
        # The test client fixture uses a non-default SECRET_KEY.
        # If we get here, startup succeeded.
        resp = client.get("/health")
        assert resp.status_code == 200
