"""Request schemas for registering with a church's QR code (`app/api/signups.py`)."""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from app.schemas.directory import Phone
from app.schemas.people import PersonChoice

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class SignUp(BaseModel):
    """What someone enters on the page that the QR code opens."""

    firstname: Name
    lastname: Name
    # Checked in the service, which explains what is wrong with it.
    email: Annotated[str, AfterValidator(lambda v: v.strip().lower())] = Field(max_length=255)
    mobile: Phone | None = None
    password: str = Field(min_length=8, max_length=128)
    # Children do not register. A parent adds them.
    is_adult: Literal[True]


class Confirmation(BaseModel):
    """The number from the email, with the ticket that `POST /join/{code}` returned."""

    ticket: str = Field(max_length=4000)
    number: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\d{6}$")]


class JoinSwitch(BaseModel):
    is_open: bool


class Approval(BaseModel):
    """An admin's yes. Without a `decision`, it stops if somebody similar is found.

    The fields are those of `NewLogin`.
    """

    decision: Literal["same", "different"] | None = None
    same_as: int | None = None
    use_new_name: bool = True
    different_from: list[PersonChoice] = []
