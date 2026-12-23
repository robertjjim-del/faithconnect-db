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

# ==============================================================================
# Module Logger
# ==============================================================================
logger = get_logger("app.services.auth")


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
        - `login()` currently signs `userid` and `username`. If protected
          endpoints (like `require_admin`) need `tid` and `role` inside the
          Bearer token, enrich the JWT payload using your membership/role lookup
          (consistent with `issue_login_token` in `app/api/auth.py`).
    """

    def __init__(self, db: Session) -> None:
        # Store the DB session/repository per request; never share across requests.
        self.db = db
        self.repo = UserRepository(db)

    def register(self, register_request) -> User:
        """Create a new user account after checking for duplicate usernames.

        What it does:
            Normalizes the username/email, rejects duplicates with `ValueError`,
            hashes the password, and persists the new `User` row.

        Usage:
            Called by `POST /register` in `app/api/auth.py`.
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
            lastlogindate=now,
        )

        logger.info("Registering user username=%s", normalized_username)
        return self.repo.create(user)

    def login(self, username: str, password: str) -> dict | None:
        """Verify credentials and return the authenticated user plus Bearer token.

        What it does:
            Looks up the user by normalized username, verifies the bcrypt hash,
            updates `lastlogindate`, and signs a JWT via `create_token`.

        Usage:
            Called by `POST /login` in `app/api/auth.py`. Returns `None` on
            invalid credentials so the router can return HTTP 401.
        """
        normalized_username = (username or "").strip().lower()
        user = self.repo.get_by_username(normalized_username)

        if not user:
            return None

        if not verify_password(password, user.password):
            return None

        user.lastlogindate = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(user)

        token = create_token(
            {
                "sub": str(user.userid),
                "userid": str(user.userid),
                "username": user.username,
            }
        )

        logger.info("User logged in userid=%s", user.userid)
        return {"user": user, "token": token}