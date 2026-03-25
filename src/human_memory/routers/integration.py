"""AC integration endpoints: account lifecycle and revocation.

These endpoints are called by AgentCafe during consent flows and revocation.
Auth is via a static service credential (AC_SERVICE_KEY), not PATs.
"""

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from human_memory.database import get_connection
from human_memory.middleware.service_auth import require_service_credential
from human_memory.services import account_service, audit_service

router = APIRouter(
    prefix="/integration",
    tags=["integration"],
    dependencies=[Depends(require_service_credential)],
)


# --- Request / Response models ---


class AccountCheckRequest(BaseModel):
    standard_version: str
    ac_human_id_hash: str = Field(..., min_length=64, max_length=64)
    consent_ref: str


class AccountCheckResponse(BaseModel):
    exists: bool
    service_account_id: str | None = None
    account_status: str | None = None
    linking_url: str | None = None


class AccountCreateRequest(BaseModel):
    standard_version: str
    ac_human_id_hash: str = Field(..., min_length=64, max_length=64)
    consent_ref: str


class AccountCreateResponse(BaseModel):
    service_account_id: str
    created: bool


class RevokeRequest(BaseModel):
    standard_version: str
    consent_ref: str
    revoked_at: str
    reason: str
    correlation_id: str


class RevokeResponse(BaseModel):
    acknowledged: bool
    correlation_id: str
    effective_at: str


# --- Helpers ---


def _check_standard_version(version: str) -> None:
    if version != "1.0":
        raise HTTPException(
            status_code=422,
            detail={
                "error": "unsupported_standard_version",
                "detail": f"Unsupported standard version: {version}. Supported: 1.0",
            },
        )


# --- Endpoints ---


@router.post("/account-check", response_model=AccountCheckResponse)
async def account_check(request: AccountCheckRequest):
    """Check if a human has an existing HM account via ac_human_id_hash binding."""
    _check_standard_version(request.standard_version)

    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT namespace_id FROM ac_namespace_bindings WHERE ac_human_id_hash = ?",
            (request.ac_human_id_hash,),
        ).fetchone()
    finally:
        conn.close()

    if row:
        return AccountCheckResponse(
            exists=True,
            service_account_id=row["namespace_id"],
            account_status="active",
        )
    return AccountCheckResponse(exists=False)


@router.post("/account-create", response_model=AccountCreateResponse)
async def account_create(request: AccountCreateRequest):
    """Create an HM account for an AC-brokered human.

    Idempotent on ac_human_id_hash: returns existing binding if present.
    """
    _check_standard_version(request.standard_version)

    conn = get_connection()
    try:
        # Check for existing binding (idempotent)
        existing = conn.execute(
            "SELECT namespace_id FROM ac_namespace_bindings WHERE ac_human_id_hash = ?",
            (request.ac_human_id_hash,),
        ).fetchone()
    finally:
        conn.close()

    if existing:
        return AccountCreateResponse(
            service_account_id=existing["namespace_id"],
            created=False,
        )

    # Create new account with synthetic email (HM requires email for accounts table)
    hash_prefix = request.ac_human_id_hash[:16]
    synthetic_email = f"ac_{hash_prefix}@ac.internal"

    account = account_service.create_account(synthetic_email)
    namespace_id = account["namespace_id"]

    # Create the AC binding (INSERT OR IGNORE handles concurrent requests for same hash)
    conn = get_connection()
    try:
        conn.execute(
            "INSERT OR IGNORE INTO ac_namespace_bindings (ac_human_id_hash, namespace_id) VALUES (?, ?)",
            (request.ac_human_id_hash, namespace_id),
        )
        conn.commit()
        # Read back to get the winner's namespace_id (may differ if we lost the race)
        row = conn.execute(
            "SELECT namespace_id FROM ac_namespace_bindings WHERE ac_human_id_hash = ?",
            (request.ac_human_id_hash,),
        ).fetchone()
    finally:
        conn.close()

    bound_namespace = row["namespace_id"]
    created = bound_namespace == namespace_id

    if created:
        audit_service.log_operation(
            issuer_id="agentcafe",
            operation="account_create",
            namespace_id=bound_namespace,
            result="success",
        )

    return AccountCreateResponse(
        service_account_id=bound_namespace,
        created=created,
    )


@router.post("/revoke", response_model=RevokeResponse)
async def revoke(request: RevokeRequest):
    """Accept a revocation for a consent_ref. Idempotent."""
    _check_standard_version(request.standard_version)

    conn = get_connection()
    try:
        conn.execute(
            "INSERT OR IGNORE INTO revoked_consent_refs (consent_ref) VALUES (?)",
            (request.consent_ref,),
        )
        conn.commit()
    finally:
        conn.close()

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    audit_service.log_operation(
        issuer_id="agentcafe",
        operation="revoke",
        namespace_id="system",
        key=request.consent_ref,
        result="success",
    )

    return RevokeResponse(
        acknowledged=True,
        correlation_id=request.correlation_id,
        effective_at=now,
    )
