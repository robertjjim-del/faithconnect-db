import os
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.session import get_db
from app.models.tenant import Tenant
from app.services.roles import get_user_tenant_role, normalize_role

# ==============================================================================
# Router Setup
# ==============================================================================
# Single router instance for tenant branding and admin onboarding endpoints.
# Keep all routes on this router so tags and OpenAPI docs stay consistent;
# avoid reassigning `router = APIRouter()` later in the file (which shadows routes).
router = APIRouter(tags=["tenants"])


# ==============================================================================
# Request / Response Schemas (Pydantic Contracts)
# ==============================================================================
class InviteLinkRequest(BaseModel):
    """Optional parameters when an admin mints a signed invite link.

    Usage:
        Send as JSON body to POST /admin/invite-link. Can be omitted/empty if
        the admin just wants a default tenant invite link.
    """

    email_hint: EmailStr | None = None
    ttl_minutes: int | None = None


class InviteLinkResponse(BaseModel):
    """Payload returned after minting a signed invite link.

    Usage:
        Admin UI displays `invite_url` (copyable for WhatsApp/email/SMS) and
        shows `tenant_name` + `expires_at` for confirmation. Never include
        temporary passwords in this response.
    """

    invite_url: str
    tenant_id: str
    tenant_name: str
    email_hint: str | None = None
    expires_at: str


# ==============================================================================
# Authorization & Data Lookup Helpers
# ==============================================================================
def require_admin(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
) -> dict:
    """FastAPI dependency that enforces tenant-admin access on protected routes.

    What it does:
        Reads the normalized role from the authenticated user context. If the
        JWT/token role is not already `admin`, it checks the `user_tenants`
        membership table via `get_user_tenant_role` for the active `tenant_id`.

    Usage:
        Add `admin_user: dict = Depends(require_admin)` to any admin-only
        endpoint. Raises HTTP 403 if the caller is not an admin.
    """
    role = normalize_role(current_user.get("role") or current_user.get("role_name"))
    tenant_id = current_user.get("tenant_id")

    if role != "admin":
        membership = get_user_tenant_role(
            db,
            user_id=current_user["user_id"],
            tenant_id=tenant_id,
        )
        role = membership["role"]
        tenant_id = membership["tenant_id"]

    if role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )

    return {**current_user, "role": role, "tenant_id": tenant_id}


def _get_tenant_record(db: Session, tenant_id: str) -> Tenant:
    """Load authoritative tenant metadata from PostgreSQL for invite signing.

    What it does:
        Tries the SQLAlchemy ORM `Tenant` lookup first, then falls back to a
        parameterized SQL query casting `tenantid::text` in case column/driver
        types differ across environments.

    Usage:
        Internal helper for invite generation so `tenant_name` comes from the
        database rather than trusting client/query parameters.
    """
    tenant = (
        db.query(Tenant)
        .filter(Tenant.tenantid == tenant_id)
        .first()
    )
    if tenant:
        return tenant

    # Fallback if tenantid column type differs in a given environment.
    row = (
        db.execute(
            text(
                "SELECT tenantid, tenantname FROM public.tenants "
                "WHERE tenantid::text = :tenant_id LIMIT 1"
            ),
            {"tenant_id": tenant_id},
        )
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Tenant not found")

    return Tenant(tenantid=row["tenantid"], tenantname=row["tenantname"])


def _get_invite_signing_secret() -> str:
    """Resolve the HMAC secret used to sign and verify invite tokens.

    What it does:
        Reads `INVITE_SIGNING_SECRET` from environment variables, falling back
        to `SECRET_KEY` for local/dev convenience.

    Usage:
        Called when minting invite tokens here (and should match the secret used
        by the invite-resolution endpoint). In production, set a dedicated
        `INVITE_SIGNING_SECRET` and rotate if ever exposed.
    """
    secret = os.getenv("INVITE_SIGNING_SECRET") or os.getenv("SECRET_KEY")
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Invite signing secret is not configured",
        )
    return secret


# ==============================================================================
# Public Endpoints
# ==============================================================================
@router.get("/tenants/by-slug/{slug}")
def get_tenant_branding(slug: str, db: Session = Depends(get_db)):
    """Return public branding details for an active organization/church slug.

    What it does:
        Normalizes `slug` (trim + lowercase) and queries active tenants
        (`statusid == 1` in `ref_status`).

    Usage:
        GET /tenants/by-slug/grace-london
        Used by web/mobile clients to fetch org name and logo before login.
    """
    clean_slug = slug.strip().lower()
    tenant = (
        db.query(Tenant)
        .filter(
            func.lower(Tenant.slug) == clean_slug,
            Tenant.statusid == 1,  # 1 = Active in ref_status
        )
        .first()
    )
    if not tenant:
        raise HTTPException(status_code=404, detail="Church not found or inactive")

    return {
        "tenant_id": str(tenant.tenantid),
        "slug": tenant.slug,
        "name": tenant.tenantname,
        "logo_url": tenant.logo_url,
    }


# ==============================================================================
# Admin Onboarding Endpoints (Signed Invite Links)
# ==============================================================================
@router.post("/admin/invite-link", response_model=InviteLinkResponse)
def create_admin_invite_link(
    payload: InviteLinkRequest | None = None,
    admin_user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Mint a short-lived, signed invite URL for remote/chat onboarding.

    What it does:
        Replaces the retired LAN QR-code PNG flow. Builds a HS256 JWT containing
        `purpose="tenant_invite"`, tenant ID/name, optional `email_hint`, a
        unique `jti` (for future one-time-use tracking), `iat`, and `exp`, then
        appends it as `?token=...` to `INVITE_LINK_BASE_URL`.

    Usage:
        POST /admin/invite-link
        Header: Authorization: Bearer <admin_jwt>
        Optional body: {"email_hint": "member@example.com", "ttl_minutes": 1440}
        The client/resolver endpoint (e.g. GET /invites/resolve?token=...) must
        verify the signature, expiry, and `purpose` before pre-filling the UI.
    """
    tenant_id = admin_user.get("tenant_id")
    if not tenant_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tenant context missing",
        )

    tenant = _get_tenant_record(db, str(tenant_id))
    tenant_name = tenant.tenantname or admin_user.get("tenant_name") or str(tenant_id)

    # Precedence: per-request TTL -> env INVITE_TTL_MINUTES -> 24h (1440 min).
    default_ttl = int(os.getenv("INVITE_TTL_MINUTES", "1440"))
    ttl_minutes = (payload.ttl_minutes if payload and payload.ttl_minutes else default_ttl)
    email_hint = payload.email_hint if payload else None

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=ttl_minutes)

    claims = {
        "purpose": "tenant_invite",
        "tid": str(tenant.tenantid),
        "tname": tenant_name,
        "email_hint": email_hint,
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }

    token = jwt.encode(claims, _get_invite_signing_secret(), algorithm="HS256")
    base_url = os.getenv("INVITE_LINK_BASE_URL", "https://app.example.com/invite").rstrip("/")
    separator = "&" if "?" in base_url else "?"
    invite_url = f"{base_url}{separator}token={token}"

    return InviteLinkResponse(
        invite_url=invite_url,
        tenant_id=str(tenant.tenantid),
        tenant_name=tenant_name,
        email_hint=email_hint,
        expires_at=expires_at.isoformat(),
    )