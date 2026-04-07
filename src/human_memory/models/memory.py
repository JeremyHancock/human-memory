"""Pydantic models for memory API request/response bodies (v2 §6)."""

from typing import Any

from pydantic import BaseModel, Field


# --- Requests ---


class StoreRequest(BaseModel):
    key: str = Field(..., description="Document key. Must match ^[a-z0-9][a-z0-9/_-]{2,127}$")
    value: Any = Field(..., description="JSON document (max 256 KB after canonicalization)")
    if_revision: int | None = Field(
        None, description="Optimistic concurrency check. Omit for unconditional write."
    )
    metadata: dict[str, Any] | None = Field(
        None,
        description="Advisory caller-reported metadata. Max 2 KB, primitive values only.",
    )


class RetrieveRequest(BaseModel):
    key: str = Field(..., description="Document key to retrieve")


class BatchRetrieveRequest(BaseModel):
    keys: list[str] = Field(..., min_length=1, description="Document keys to retrieve (max 50)")


class ListRequest(BaseModel):
    prefix: str | None = Field(None, description="Optional prefix filter")
    limit: int = Field(50, ge=1, le=200, description="Page size (max 200)")
    cursor: str | None = Field(None, description="Opaque pagination cursor")


# --- Responses ---


class StoreResponse(BaseModel):
    status: str = "stored"
    key: str
    revision: int
    size_bytes: int
    content_sha256: str


class RetrieveResponseFound(BaseModel):
    found: bool = True
    key: str
    revision: int
    value: Any
    size_bytes: int
    created_by_jti: str | None = None
    last_modified_by_jti: str | None = None
    updated_at: str
    metadata: dict[str, Any] | None = None


class RetrieveResponseNotFound(BaseModel):
    found: bool = False
    key: str


class BatchRetrieveResponse(BaseModel):
    results: list[RetrieveResponseFound | RetrieveResponseNotFound]


class ListKeyEntry(BaseModel):
    key: str
    revision: int
    size_bytes: int
    created_by_jti: str | None = None
    last_modified_by_jti: str | None = None
    updated_at: str
    metadata: dict[str, Any] | None = None


class ListResponse(BaseModel):
    keys: list[ListKeyEntry]
    next_cursor: str | None = None
    total_count: int


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, description="Full-text search query")
    limit: int = Field(20, ge=1, le=200, description="Max results to return")


class SearchResultEntry(BaseModel):
    key: str
    snippet: str
    score: float
    revision: int
    size_bytes: int
    updated_at: str


class SearchResponse(BaseModel):
    results: list[SearchResultEntry]
    query: str
    total_results: int


class BriefingPrefixEntry(BaseModel):
    prefix: str
    count: int


class BriefingRecentKey(BaseModel):
    key: str
    revision: int
    size_bytes: int
    updated_at: str


class BriefingQuota(BaseModel):
    used_bytes: int
    max_bytes: int
    used_documents: int
    max_documents: int


class BriefingResponse(BaseModel):
    total_documents: int
    total_bytes: int
    last_activity: str | None
    top_prefixes: list[BriefingPrefixEntry]
    recent_keys: list[BriefingRecentKey]
    quota: BriefingQuota
