"""Pydantic models for authentication, accounts, and tokens."""

from pydantic import BaseModel, Field


class TokenClaims(BaseModel):
    """Validated JWT claims extracted from a PAT."""

    iss: str  # "human-memory" for PATs
    sub: str  # namespace_id
    scopes: list[str]
    exp: int
    iat: int
    jti: str
    prefixes: list[str] | None = None  # None = full namespace access


class AccountInfo(BaseModel):
    """Public account information."""

    id: str
    email: str
    namespace_id: str
    created_at: str


class PATInfo(BaseModel):
    """Personal Access Token metadata (never includes the token value itself)."""

    jti: str
    name: str
    scopes: list[str]
    prefixes: list[str] | None = None
    created_at: str
    expires_at: str
    last_used_at: str | None = None


class PATCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100, description="Human-readable token name")
    scopes: list[str] = Field(
        ...,
        min_length=1,
        description="Granted scopes: memory:store, memory:retrieve, memory:list, memory:search",
    )
    prefixes: list[str] | None = Field(
        None,
        description="Optional prefix restrictions. Each must end with /. None = full namespace access.",
    )
    expires_in_days: int = Field(90, ge=1, le=365, description="Token lifetime in days (max 365)")


class PATCreateResponse(BaseModel):
    """Returned once at PAT creation. The token value is never shown again."""

    token: str
    jti: str
    name: str
    scopes: list[str]
    prefixes: list[str] | None = None
    expires_at: str


class LoginRequest(BaseModel):
    email: str = Field(..., description="Email address for magic link")


class SessionInfo(BaseModel):
    account_id: str
    session_id: str
    expires_at: str


class ArtifactClaims(BaseModel):
    """Validated claims from an AC per-request artifact JWT."""

    iss: str  # "agentcafe"
    aud: str  # "human-memory"
    sub: str  # namespace_id (service_account_id)
    exp: int
    iat: int
    jti: str
    action: str  # store, retrieve, list, search, briefing
    scopes: list[str]  # ["human-memory:store"]
    consent_ref: str
    ac_human_id_hash: str
    identity_binding: str  # broker_delegated, service_native, email_match
    request_hash: str
    standard_version: str  # "1.0"
