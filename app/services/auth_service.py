# -*- coding: utf-8 -*-
"""Authentication business logic for registration and login.

Created on Wed May 20 21:54:56 2026
@author: jsharon
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.logger import get_logger
from app.core.security import create_token, hash_password, verify_password
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.services.roles import get_user_tenant_role

# ==============================================================================
# Module Logger
# ==============================================================================
logger = get_logger("app.services.auth")


class AccountDisabledError(Exception):
    """The username and password are right, but the account is not active."""


# ==============================================================================
# AuthService
# ==============================================================================
class AuthService:
    """Coordinates user registration and credential verification.

    What it does:
        Enforces uniqueness checks, hashes passwords via `app.core.security`,
        persists `User` records through `UserRepository`, and issues JWT tokens.

    Usage:
        service = AuthService(db)
        user = service.register(request)
        session = service.login(username, password)

    Maintenance note for graduates:
        - Keep HTTP status codes out of this service; raise domain errors like
          `ValueError` so `app/api/auth.py` controls the HTTP response.
        - `login()` returns only the fields the app needs. Never return the
          `User` object itself, because it carries the password hash.
    """

    def __init__(self, db: Session) -> None:
        # Store the DB session/repository per request; never share across requests.
        self.db = db
        self.repo = UserRepository(db)

    def register(
        self,
        register_request,
        tenant_id: str | None = None,
        created_by: str | None = None,
        commit: bool = True,
    ) -> User:
        """Create a new user account after checking for duplicate usernames.

        What it does:
            Normalizes the username/email, rejects duplicates with `ValueError`,
            hashes the password, and persists the new `User` row. When
            `tenant_id` is given, also links the user to that church. `created_by`
            is the userid of the admin, kept in the audit columns.

        Usage:
            Called by `app/services/logins.py`, which passes the admin's own
            church and commits the login together with its person. `app/create_admin.py` leaves `tenant_id` out and
            adds the link itself, with the admin role.
        """
        normalized_username = register_request.username.strip().lower()

        if self.repo.get_by_username(normalized_username):
            raise ValueError("Username already exists")

        now = datetime.now(timezone.utc)
        user = User(
            userid=uuid.uuid4(),
            username=normalized_username,
            password=hash_password(register_request.password),
            firstname=register_request.firstname.strip(),
            lastname=register_request.lastname.strip(),
            status="active",
            createdate=now,
            createdby=uuid.UUID(created_by) if created_by else None,
            lastlogindate=now,
        )

        logger.info("Registering user username=%s", normalized_username)
        return self.repo.create(user, tenant_id=tenant_id, commit=commit)

    def login(self, username: str, password: str) -> dict | None:
        """Verify credentials and return the user's details, role and Bearer token.

        What it does:
            Looks up the user by normalized username, verifies the bcrypt hash,
            updates `lastlogindate`, and signs a JWT via `create_token`.

        Usage:
            Called by `POST /login` in `app/api/auth.py`. Returns `None` on
            invalid credentials so the router can return HTTP 401, and raises
            `AccountDisabledError` if the account is not active.
        """
        normalized_username = (username or "").strip().lower()
        user = self.repo.get_by_username(normalized_username)

        if not user:
            return None

        if not verify_password(password, user.password):
            return None

        # Checked after the password, so strangers cannot find out which accounts
        # are disabled.
        if not user.is_active:
            logger.warning("Login refused for inactive userid=%s", user.userid)
            raise AccountDisabledError

        return self.start_session(user)

    def start_session(self, user: User) -> dict:
        """Record the sign-in and return the user's details, role and Bearer token.

        Usage:
            Only for a user who has just proved who they are, with a password or
            with a valid password-reset link.
        """
        user.lastlogindate = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(user)

        user_id = str(user.userid)
        membership = get_user_tenant_role(self.db, user_id=user_id)
        token = create_token(
            {
                "sub": user_id,
                "userid": user_id,
                "username": user.username,
                "tid": membership["tenant_id"],
                "role": membership["role"],
                "role_name": membership["role_name"],
            }
        )

        logger.info("User logged in userid=%s", user.userid)
        return {
            "user": {
                "userid": user_id,
                "username": user.username,
                "firstname": user.firstname,
                "lastname": user.lastname,
            },
            "tenant_id": membership["tenant_id"],
            "tenant_name": membership["tenant_name"],
            "role": membership["role"],
            "role_name": membership["role_name"],
            "token": token,
            "token_type": "bearer",
        }
