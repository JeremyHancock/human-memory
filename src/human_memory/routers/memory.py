"""Memory API routes: POST /memory/store, /memory/retrieve, /memory/list (Step 5)."""

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from human_memory.middleware.auth_middleware import require_scope
from human_memory.middleware.rate_limiter import check_rate_limit
from human_memory.models.auth import TokenClaims
from human_memory.models.memory import (
    ListRequest,
    RetrieveRequest,
    SearchRequest,
    StoreRequest,
)
from human_memory.services.memory_service import MemoryOperationError
from human_memory.services import memory_service

router = APIRouter(prefix="/memory", tags=["memory"])


@router.post("/store")
async def store(
    request: StoreRequest,
    claims: TokenClaims = Depends(require_scope("memory:store")),
):
    """Create or replace a JSON document at a key."""
    check_rate_limit(claims.sub, "store")

    try:
        result = memory_service.store(
            namespace_id=claims.sub,
            key=request.key,
            value=request.value,
            metadata=request.metadata,
            if_revision=request.if_revision,
            issuer_id=claims.iss,
            token_jti=claims.jti,
            allowed_prefixes=claims.prefixes,
        )
        return result
    except MemoryOperationError as e:
        return JSONResponse(
            status_code=e.status_code,
            content={"error": e.error_code, "detail": e.detail, **e.extra},
        )


@router.post("/retrieve")
async def retrieve(
    request: RetrieveRequest,
    claims: TokenClaims = Depends(require_scope("memory:retrieve")),
):
    """Retrieve a document by exact key. Returns 200 with found: true/false, never 404."""
    check_rate_limit(claims.sub, "retrieve")

    try:
        result = memory_service.retrieve(
            namespace_id=claims.sub,
            key=request.key,
            issuer_id=claims.iss,
            token_jti=claims.jti,
            allowed_prefixes=claims.prefixes,
        )
        return result
    except MemoryOperationError as e:
        return JSONResponse(
            status_code=e.status_code,
            content={"error": e.error_code, "detail": e.detail, **e.extra},
        )


@router.post("/list")
async def list_keys(
    request: ListRequest,
    claims: TokenClaims = Depends(require_scope("memory:list")),
):
    """List keys with optional prefix filter. Returns metadata only, never values."""
    check_rate_limit(claims.sub, "list")

    try:
        result = memory_service.list_keys(
            namespace_id=claims.sub,
            prefix=request.prefix,
            limit=request.limit,
            cursor=request.cursor,
            issuer_id=claims.iss,
            token_jti=claims.jti,
            allowed_prefixes=claims.prefixes,
        )
        return result
    except MemoryOperationError as e:
        return JSONResponse(
            status_code=e.status_code,
            content={"error": e.error_code, "detail": e.detail, **e.extra},
        )


@router.post("/search")
async def search(
    request: SearchRequest,
    claims: TokenClaims = Depends(require_scope("memory:search")),
):
    """Full-text search across namespace. Returns snippets, never full values."""
    check_rate_limit(claims.sub, "search")

    try:
        result = memory_service.search(
            namespace_id=claims.sub,
            query=request.query,
            limit=request.limit,
            issuer_id=claims.iss,
            token_jti=claims.jti,
            allowed_prefixes=claims.prefixes,
        )
        return result
    except MemoryOperationError as e:
        return JSONResponse(
            status_code=e.status_code,
            content={"error": e.error_code, "detail": e.detail, **e.extra},
        )


@router.post("/briefing")
async def get_briefing(
    claims: TokenClaims = Depends(require_scope("memory:list")),
):
    """Namespace briefing for agent context injection. Returns structured summary."""
    check_rate_limit(claims.sub, "list")

    result = memory_service.briefing(
        namespace_id=claims.sub,
        issuer_id=claims.iss,
        token_jti=claims.jti,
        allowed_prefixes=claims.prefixes,
    )
    return result
