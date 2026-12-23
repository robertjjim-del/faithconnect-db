"""SQLAlchemy ORM model for multi-tenant organizations.

@author: jsharon
"""

import uuid

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID

from app.db.base import Base


# ==============================================================================
# Tenant ORM Model (`public.tenant`)
# ==============================================================================
class Tenant(Base):
    """Represents a tenant organization (e.g., church or workspace) in PostgreSQL.

    What it does:
        Maps the `tenant` table used for branding lookups (`GET /tenants/by-slug/{slug}`),
        admin authorization checks (`require_admin`), and authoritative tenant
        metadata when minting signed invite links (`POST /admin/invite-link`).

    Usage:
        Queried via SQLAlchemy `Session` in `app/api/tenants.py` and membership
        services. Always resolve `tenantname` from this table (or a verified
        invite token) rather than trusting raw query parameters from clients.

    Maintenance note for graduates:
        - Keep table/column names aligned with PostgreSQL migrations (`tenantid`,
          `tenantname`, `slug`, `statusid`).
        - Unlike `User`, `tenantid` does not set `default=uuid.uuid4` here; ensure
          inserts supply a UUID explicitly or via a database default.
        - `statusid` references `ref_status.statusid` (`1` = Active in current
          queries); verify status codes before changing active-tenant filters.
    """

    __tablename__ = "tenant"

    # Primary tenant identifier (UUID) referenced by memberships and JWT `tid` claims.
    tenantid = Column(UUID(as_uuid=True), primary_key=True)

    # Display name shown in admin screens, invite previews, and resolved token payloads.
    tenantname = Column(String, nullable=False)

    # Optional creation timestamp (timezone-aware UTC when populated).
    createddate = Column(DateTime(timezone=True), nullable=True)

    # Unique URL-safe identifier used for public branding lookups.
    slug = Column(Text, unique=True, nullable=False)

    # Optional branding asset URL for web/mobile onboarding screens.
    logo_url = Column(Text, nullable=True)

    # Lifecycle status FK (e.g., 1 = Active in `ref_status`).
    statusid = Column(Integer, ForeignKey("ref_status.statusid"), nullable=False)