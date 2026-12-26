# -*- coding: utf-8 -*-
"""Repository layer for `User` persistence operations.

Created on Wed May 20 21:53:57 2026
@author: jsharon
"""

import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.user import User
from app.services.roles import MEMBER_ROLE_NAME


# ==============================================================================
# UserRepository
# ==============================================================================
class UserRepository:
    """Encapsulates SQLAlchemy queries and writes against the `userapp` table.

    What it does:
        Provides a narrow data-access boundary so services (such as `AuthService`)
        do not scatter ORM query syntax across routers or business logic.

    Usage:
        repo = UserRepository(db)
        user = repo.get_by_username("member@example.com")

    Maintenance note for graduates:
        - `create()` saves the user and the church link in one commit, so a
          failure cannot leave an account without its church.
    """

    def __init__(self, db: Session) -> None:
        # Request-scoped SQLAlchemy session (typically injected via FastAPI `Depends(get_db)`).
        self.db = db

    def get_by_username(self, username: str) -> User | None:
        """Fetch a user by normalized username/email, or `None` if not found."""
        normalized = (username or "").strip().lower()
        return self.db.query(User).filter(User.username == normalized).first()

    def get_by_id(self, user_id: uuid.UUID | str) -> User | None:
        """Fetch a user by primary key, or `None` if not found."""
        return self.db.get(User, uuid.UUID(str(user_id)))

    def create(self, user: User, tenant_id: str | None = None, commit: bool = True) -> User:
        """Persist a new `User`, linked to a church when `tenant_id` is given.

        The link gets the Member role, which gives no admin access. It stays empty,
        with the same effect, if `ref_role` has no Member role. With `commit` false,
        the caller commits, together with what else belongs to the new login.
        """
        self.db.add(user)
        if tenant_id is not None:
            self.db.flush()
            self.add_to_church(user, tenant_id, user.createdby)
        if commit:
            self.db.commit()
            self.db.refresh(user)
        else:
            self.db.flush()
        return user

    def add_to_church(
        self, user: User, tenant_id: str, created_by: uuid.UUID | str | None
    ) -> None:
        """Let a login open a church, as a member. Does not commit."""
        self.db.execute(
            text(
                "INSERT INTO public.user_tenants (userid, tenantid, role_id, createdby) "
                "VALUES (CAST(:user_id AS uuid), CAST(:tenant_id AS uuid), "
                "(SELECT roleid FROM public.ref_role WHERE rolename = :role_name), "
                "CAST(:created_by AS uuid))"
            ),
            {
                "user_id": str(user.userid),
                "tenant_id": str(tenant_id),
                "role_name": MEMBER_ROLE_NAME,
                "created_by": str(created_by) if created_by else None,
            },
        )
