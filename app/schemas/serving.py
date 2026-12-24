"""Request schemas for roles and safeguarding checks (`app/api/serving.py`)."""

from datetime import date
from typing import Annotated

from pydantic import BaseModel, StringConstraints, model_validator

from app.schemas.people import PersonChoice


class NewRole(PersonChoice):
    role_id: int
    start: date


class RoleDates(BaseModel):
    start: date
    # The last day in the role. Empty while the person still has it.
    end: date | None = None

    @model_validator(mode="after")
    def _ends_later(self):
        if self.end is not None and self.end < self.start:
            raise ValueError("the end must be after the start")
        return self


class CheckDetails(BaseModel):
    """What is kept about a check. The certificate itself is never stored."""

    type_id: int
    level_id: int
    # Empty while the church is waiting for the result.
    issued: date | None = None
    expires: date | None = None
    authority: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""

    @model_validator(mode="after")
    def _dates_make_sense(self):
        if self.issued is not None and self.issued > date.today():
            raise ValueError("the issue date is in the future")
        if self.expires is not None and (self.issued is None or self.expires < self.issued):
            raise ValueError("the expiry date must be after the issue date")
        return self


class NewCheck(CheckDetails):
    # The role that needs this check.
    role_assignment_id: int
