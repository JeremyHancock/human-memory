"""Memory API routes: POST /memory/store, /memory/retrieve, /memory/list (Step 5)."""

from fastapi import APIRouter, Depends, Response
from fastapi.responses import JSONResponse

from human_memory.middleware.auth_middleware import require_scope
from human_memory.middleware.rate_limiter import check_rate_limit
from human_memory.models.auth import TokenClaims
from human_memory.config import settings
from human_memory.models.memory import (
    BatchRetrieveRequest,
    BatchRetrieveResponse,
    BriefingResponse,
    ListRequest,
    ListResponse,
    RetrieveRequest,
    RetrieveResponseFound,
    RetrieveResponseNotFound,
    SearchRequest,
    SearchResponse,
    StoreRequest,
    StoreResponse,
)
from human_memory.services.memory_service import MemoryOperationError
from human_memory.services import memory_service

router = APIRouter(prefix="/memory", tags=["memory"])


def _set_rate_limit_headers(response: Response, info: dict) -> None:
    response.headers["X-RateLimit-Limit"] = str(info["limit"])
    response.headers["X-RateLimit-Remaining"] = str(info["remaining"])


@router.post("/store", response_model=StoreResponse)
async def store(
    request: StoreRequest,
    response: Response,
    claims: TokenClaims = Depends(require_scope("memory:store")),
):
    """Create or replace a JSON document at a key."""
    rate_info = check_rate_limit(claims.sub, "store")
    _set_rate_limit_headers(response, rate_info)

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


@router.post("/retrieve", response_model=RetrieveResponseFound | RetrieveResponseNotFound)
async def retrieve(
    request: RetrieveRequest,
    response: Response,
    claims: TokenClaims = Depends(require_scope("memory:retrieve")),
):
    """Retrieve a document by exact key. Returns 200 with found: true/false, never 404."""
    rate_info = check_rate_limit(claims.sub, "retrieve")
    _set_rate_limit_headers(response, rate_info)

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


@router.post("/retrieve-batch", response_model=BatchRetrieveResponse)
async def retrieve_batch(
    request: BatchRetrieveRequest,
    response: Response,
    claims: TokenClaims = Depends(require_scope("memory:retrieve")),
):
    """Retrieve multiple documents by exact keys. Each key returns found: true/false."""
    rate_info = check_rate_limit(claims.sub, "retrieve", cost=len(request.keys))
    _set_rate_limit_headers(response, rate_info)

    try:
        result = memory_service.retrieve_batch(
            namespace_id=claims.sub,
            keys=request.keys,
            max_keys=settings.BATCH_RETRIEVE_MAX_KEYS,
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


@router.post("/list", response_model=ListResponse)
async def list_keys(
    request: ListRequest,
    response: Response,
    claims: TokenClaims = Depends(require_scope("memory:list")),
):
    """List keys with optional prefix filter. Returns metadata only, never values."""
    rate_info = check_rate_limit(claims.sub, "list")
    _set_rate_limit_headers(response, rate_info)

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


@router.post("/search", response_model=SearchResponse)
async def search(
    request: SearchRequest,
    response: Response,
    claims: TokenClaims = Depends(require_scope("memory:search")),
):
    """Full-text search across namespace. Returns snippets, never full values."""
    rate_info = check_rate_limit(claims.sub, "search")
    _set_rate_limit_headers(response, rate_info)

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


@router.post("/briefing", response_model=BriefingResponse)
async def get_briefing(
    response: Response,
    claims: TokenClaims = Depends(require_scope("memory:list")),
):
    """Namespace briefing for agent context injection. Returns structured summary."""
    rate_info = check_rate_limit(claims.sub, "list")
    _set_rate_limit_headers(response, rate_info)

    result = memory_service.briefing(
        namespace_id=claims.sub,
        issuer_id=claims.iss,
        token_jti=claims.jti,
        allowed_prefixes=claims.prefixes,
    )
    return result
