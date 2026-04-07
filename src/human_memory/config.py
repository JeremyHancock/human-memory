"""Environment-based configuration via pydantic-settings."""

from pathlib import Path

from pydantic_settings import BaseSettings

VERSION = "1.0.0"


class Settings(BaseSettings):
    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}

    # Base
    BASE_URL: str = "http://localhost:8000"
    SECRET_KEY: str = "change-me-in-production"

    # Database
    DATABASE_PATH: str = "data/human_memory.db"

    # RS256 keys
    JWT_PRIVATE_KEY_PATH: str = "data/keys/private.pem"
    JWT_PUBLIC_KEY_PATH: str = "data/keys/public.pem"

    # Email (Resend HTTP API — SMTP_PASSWORD holds the API key)
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = "noreply@humanmemory.dev"

    # Magic link
    MAGIC_LINK_EXPIRY: int = 900  # 15 minutes

    # Session
    SESSION_EXPIRY: int = 604800  # 7 days

    # PAT
    PAT_MAX_TTL_DAYS: int = 365

    # Quotas
    NAMESPACE_MAX_BYTES: int = 100 * 1024 * 1024  # 100 MB
    NAMESPACE_MAX_DOCUMENTS: int = 10_000
    DOCUMENT_MAX_BYTES: int = 256 * 1024  # 256 KB
    METADATA_MAX_BYTES: int = 2048  # 2 KB

    # Rate limits (per minute, per namespace)
    RATE_LIMIT_STORE: int = 60
    RATE_LIMIT_RETRIEVE: int = 120
    RATE_LIMIT_LIST: int = 120
    RATE_LIMIT_SEARCH: int = 120

    # Batch operations
    BATCH_RETRIEVE_MAX_KEYS: int = 50

    # AgentCafe integration
    AC_SERVICE_KEY: str = ""  # Static API key for AC. Empty = AC integration disabled.
    AC_JWKS_URL: str = "https://agentcafe.io/.well-known/jwks.json"
    AC_JWKS_CACHE_TTL_SECONDS: int = 300  # 5 minutes

    # Admin
    ADMIN_API_KEY: str = ""
    BACKUP_PATH: str = "data/backups"
    BACKUP_INTERVAL_SECONDS: int = 86400  # 24 hours
    BACKUP_MAX_COUNT: int = 7  # Keep last N backups, delete older ones
    WAL_CHECKPOINT_INTERVAL_SECONDS: int = 300

    # Logging
    LOG_LEVEL: str = "info"
    LOG_FORMAT: str = "json"

    @property
    def database_dir(self) -> Path:
        return Path(self.DATABASE_PATH).parent

    @property
    def keys_dir(self) -> Path:
        return Path(self.JWT_PRIVATE_KEY_PATH).parent


settings = Settings()
