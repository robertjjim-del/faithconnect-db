# -*- coding: utf-8 -*-
"""Repository layer for `User` persistence operations.

Created on Wed May 20 21:53:57 2026
@author: jsharon
"""

import uuid

from sqlalchemy.orm import Session

from app.models.user import User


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
        - `create()` commits and refreshes immediately. If future onboarding
          flows must atomically create both a `User` and a tenant membership
          row, consider adding an explicit `commit: bool = True` parameter or
          handling transactions in the service layer.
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

    def create(self, user: User) -> User:
        """Persist a new `User` ORM instance and refresh DB-generated fields."""
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user