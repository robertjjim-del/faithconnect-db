"""SQLAlchemy ORM model for application user accounts.

Created on Wed May 20 21:45:49 2026
@author: jsharon
"""

import uuid

from sqlalchemy import Column, DateTime, String, func
from sqlalchemy.dialects.postgresql import UUID

from app.db.base import Base
from app.models.audit import AuditMixin


# ==============================================================================
# User ORM Model (`public.userapp`)
# ==============================================================================
class User(AuditMixin, Base):
    """Represents an authenticated user account in PostgreSQL.

    What it does:
        Maps the `userapp` table used by registration, temporary member
        provisioning, login verification, and password-reset flows.

    Usage:
        Queried and mutated via SQLAlchemy `Session` inside `AuthService` and
        password-recovery helpers. Tenant memberships and role assignments live
        separately (e.g., `user_tenants` / `get_user_tenant_role`), so a single
        user record can belong to an organization without duplicating credentials.

    Maintenance note for graduates:
        - `password` MUST store a bcrypt hash (never plaintext or reversible text).
        - Keep `username` normalized/unique to match login and email-hint lookups.
        - Avoid adding invite tokens or temporary passwords as columns on this table.
    """

    __tablename__ = "userapp"

    # Primary UUID generated client-side when not supplied by PostgreSQL.
    userid = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Unique login identifier (typically email address in onboarding flows).
    username = Column(String, unique=True, index=True, nullable=False)

    # Bcrypt password hash produced by `app.core.security.hash_password`.
    password = Column(String, nullable=False)

    # Optional profile attributes populated during registration or admin setup.
    firstname = Column(String)
    lastname = Column(String)

    # Account lifecycle state. Only "active" accounts can log in (see `is_active`).
    status = Column(String)

    # Audit timestamps managed in UTC/timezone-aware PostgreSQL columns.
    createdate = Column(DateTime(timezone=True), server_default=func.now())
    lastlogindate = Column(DateTime(timezone=True), nullable=True)

    @property
    def is_active(self) -> bool:
        """True only for "active" accounts; a missing or unknown status is not active."""
        return (self.status or "").strip().lower() == "active"
