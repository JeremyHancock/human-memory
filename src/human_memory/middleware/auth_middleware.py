"""Bearer token validation middleware and dependency injection (Step 4)."""

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

import jwt as pyjwt

from human_memory.models.auth import TokenClaims
from human_memory.services import token_service

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_token_claims(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> TokenClaims:
    """FastAPI dependency: validate Bearer token and return claims.

    Raises 401 for missing/invalid/expired/revoked tokens.
    """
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
