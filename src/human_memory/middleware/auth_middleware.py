"""Bearer token validation middleware and dependency injection.

Dual auth: routes between PAT auth and AC artifact auth based on
the presence of the X-AgentCafe-Authorization header.
"""

import secrets

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

import jwt as pyjwt

from human_memory.config import settings
from human_memory.models.auth import TokenClaims
from human_memory.services import artifact_service, token_service

bearer_scheme = HTTPBearer(auto_error=False)

# AC scopes → HM scopes mapping.
_AC_TO_HM_SCOPE = {
    "human-memory:store": "memory:store",
    "human-memory:retrieve": "memory:retrieve",
    "human-memory:list": "memory:list",
    "human-memory:search": "memory:search",
    "human-memory:briefing": "memory:list",  # briefing uses list scope
}


def _map_ac_scopes(ac_scopes: list[str]) -> list[str]:
    """Map AC scope strings to HM scope strings."""
    return [_AC_TO_HM_SCOPE[s] for s in ac_scopes if s in _AC_TO_HM_SCOPE]


def _validate_service_credential(credentials: HTTPAuthorizationCredentials | None) -> None:
    """Validate the AC service credential from Authorization header."""
    if not settings.AC_SERVICE_KEY:
        raise HTTPException(
            status_code=401,
            detail={"error": "unauthorized", "detail": "AC integration not configured"},
        )
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail={"error": "unauthorized", "detail": "Missing Authorization header"},
        )
    if not secrets.compare_digest(credentials.credentials, settings.AC_SERVICE_KEY):
        raise HTTPException(
            status_code=401,
            detail={"error": "unauthorized", "detail": "Invalid service credential"},
        )


async def get_current_token_claims(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> TokenClaims:
    """FastAPI dependency: validate Bearer token and return claims.

    If X-AgentCafe-Authorization header is present, uses artifact auth path.
    Otherwise uses existing PAT auth path.
    """
    ac_header = request.headers.get("X-AgentCafe-Authorization")

    if ac_header:
        # --- Artifact auth path ---

        # 1. Validate service credential from Authorization header
        _validate_service_credential(credentials)

        # 2. Extract artifact JWT from X-AgentCafe-Authorization
        if not ac_header.startswith("Bearer "):
            raise HTTPException(
                status_code=401,
                detail={
                    "error": "artifact_missing",
                    "detail": "Invalid X-AgentCafe-Authorization format",
                },
            )
        artifact_jwt = ac_header[7:]

        # 3. Read raw body (Starlette caches after first read)
        body_bytes = await request.body()

        # 4. Validate artifact (raises HTTPException on failure)
        artifact_claims = artifact_service.validate_artifact(
            artifact_jwt,
            request.method,
            request.url.path,
            body_bytes,
        )

        # 5. Map to TokenClaims (downstream code unchanged)
        return TokenClaims(
            iss=artifact_claims.iss,  # "agentcafe"
            sub=artifact_claims.sub,  # namespace_id
            scopes=_map_ac_scopes(artifact_claims.scopes),
            exp=artifact_claims.exp,
            iat=artifact_claims.iat,
            jti=artifact_claims.jti,
        )

    # --- Existing PAT auth path (unchanged) ---
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail={"error": "unauthorized", "detail": "Missing Authorization header"},
        )

    try:
        claims = token_service.validate_token(credentials.credentials)
    except pyjwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=401,
            detail={"error": "unauthorized", "detail": "Token has expired"},
        ) from exc
    except pyjwt.InvalidTokenError as e:
        raise HTTPException(
            status_code=401,
            detail={"error": "unauthorized", "detail": str(e)},
        ) from e

    return claims


def require_scope(required_scope: str):
    """Factory for a dependency that checks a specific scope."""

    async def check_scope(
        claims: TokenClaims = Depends(get_current_token_claims),
    ) -> TokenClaims:
        if required_scope not in claims.scopes:
            raise HTTPException(
                status_code=403,
                detail={
                    "error": "scope_insufficient",
                    "detail": f"Token does not grant '{required_scope}'",
                },
            )
        return claims

    return check_scope
