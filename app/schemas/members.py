"""Request/response schemas for the admin member screens (`app/api/members.py`)."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class RoleOption(BaseModel):
    """One choice in the role dropdown, read from `ref_role`."""

    role_id: int
    role_name: str
    is_admin: bool


class Member(BaseModel):
    """One account in the admin's church. Never add the password hash here."""

    userid: uuid.UUID
    username: str | None
    firstname: str | None
    lastname: str | None
    role_id: int | None
    role_name: str | None
    is_active: bool
    registered_at: datetime | None
    # Empty until the member has signed in for the first time.
    last_login_at: datetime | None
    is_you: bool
    # They can be removed from this church, but not deactivated.
    in_other_church: bool


class MemberRemoved(BaseModel):
    """What the admin may have to do after removing someone."""

    # Coming rota jobs that they were going to do.
    rota_jobs: int


class MemberUpdate(BaseModel):
    """Changes to one member. Fields that are left out stay as they are.

    Send `"role_id": null` to remove the role.
    """

    role_id: int | None = None
    status: Literal["active", "inactive"] | None = None
