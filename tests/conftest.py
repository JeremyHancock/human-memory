"""Shared test fixtures: temp database, keys, test client."""
# pylint: disable=redefined-outer-name

from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    """Isolate every test with its own database and key directory."""
    db_path = str(tmp_path / "test.db")
    keys_dir = tmp_path / "keys"
    keys_dir.mkdir()
    priv_key = str(keys_dir / "private.pem")
    pub_key = str(keys_dir / "public.pem")

    monkeypatch.setenv("DATABASE_PATH", db_path)
    monkeypatch.setenv("JWT_PRIVATE_KEY_PATH", priv_key)
    monkeypatch.setenv("JWT_PUBLIC_KEY_PATH", pub_key)
    monkeypatch.setenv("SECRET_KEY", "test-secret-key-for-testing")
    monkeypatch.setenv("BASE_URL", "http://localhost:8000")
    monkeypatch.setenv("LOG_LEVEL", "warning")

    # Reload settings with new env
    from human_memory.config import Settings

    new_settings = Settings()
    monkeypatch.setattr("human_memory.config.settings", new_settings)

    # Also patch any module that imported settings directly
    import human_memory.database

    monkeypatch.setattr(human_memory.database, "get_database_path", lambda: Path(db_path))

    import human_memory.services.token_service as ts

    monkeypatch.setattr(ts, "settings", new_settings)
    ts._key_cache["private"] = None  # pylint: disable=protected-access
    ts._key_cache["public"] = None  # pylint: disable=protected-access
    with ts._last_used_lock:  # pylint: disable=protected-access
        ts._last_used_buffer.clear()  # pylint: disable=protected-access

    import human_memory.main as main_mod

    monkeypatch.setattr(main_mod, "settings", new_settings)

    import human_memory.middleware.auth_middleware as auth_mw_mod

    monkeypatch.setattr(auth_mw_mod, "settings", new_settings)

    import human_memory.middleware.service_auth as sa_mod

    monkeypatch.setattr(sa_mod, "settings", new_settings)

    import human_memory.services.jwks_service as jwks_mod

    monkeypatch.setattr(jwks_mod, "settings", new_settings)

    # Generate keys and init DB
    from human_memory.utils.crypto import generate_rsa_keypair
    from human_memory.database import init_database

    generate_rsa_keypair(priv_key, pub_key)
    init_database()


@pytest.fixture
def test_account():
    """Create a test account and return its dict."""
    from human_memory.services.account_service import create_account

    return create_account("test@example.com")


@pytest.fixture
def test_pat(test_account):
    """Create a test PAT with all scopes. Returns (token_str, jti, account)."""
    from human_memory.services.token_service import create_pat

    token_str, jti, _expires_at = create_pat(
        account_id=test_account["id"],
        namespace_id=test_account["namespace_id"],
        scopes=["memory:store", "memory:retrieve", "memory:list"],
        name="test-token",
        expires_in_days=30,
    )
    return token_str, jti, test_account


@pytest.fixture
def prefix_scoped_pat(test_account):
    """Create a PAT scoped to travel/ prefix with all scopes. Returns (token_str, jti, account)."""
    from human_memory.services.token_service import create_pat

    token_str, jti, _expires_at = create_pat(
        account_id=test_account["id"],
        namespace_id=test_account["namespace_id"],
        scopes=["memory:store", "memory:retrieve", "memory:list", "memory:search"],
        name="prefix-scoped-token",
        expires_in_days=30,
        prefixes=["travel/"],
    )
    return token_str, jti, test_account


@pytest.fixture
def client():
    """FastAPI test client."""
    from human_memory.main import app

    return TestClient(app)


@pytest.fixture
def authed_client(client, test_pat):
    """Test client with Authorization header set."""
    token_str, _jti, account = test_pat
    client.headers["Authorization"] = f"Bearer {token_str}"
    return client, account
