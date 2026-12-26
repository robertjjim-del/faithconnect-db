"""Request schemas for guests on the rota (`app/api/guests.py`)."""

from datetime import date
from typing import Annotated, Self

from pydantic import AfterValidator, BaseModel, StringConstraints, model_validator

from app.schemas.directory import _phone

Words = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
    AfterValidator(lambda v: " ".join(v.split())),
]


class GuestDetails(BaseModel):
    """Someone from outside the church. Members see the name and where they come from."""

    name: Words
    # Such as "Grace Church, Croydon".
    comes_from: Words | None = None
    # Only admins see it.
    phone: Annotated[str, AfterValidator(_phone)] | None = None


class RotaGuest(BaseModel):
    """A guest for a job on a date: one from `GET /admin/guests`, or a new one."""

    date: date
    guest_id: int | None = None
    guest: GuestDetails | None = None
    # The `party_id` of the person who declined, who is then taken off.
    instead_of: int | None = None

    @model_validator(mode="after")
    def _one_guest(self) -> Self:
        if (self.guest_id is None) == (self.guest is None):
            raise ValueError("send either guest_id or guest")
        return self
