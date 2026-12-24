"""Request schemas for possible duplicates and new logins (`app/api/duplicates.py`)."""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, EmailStr, Field, StringConstraints

from app.schemas.directory import Phone
from app.schemas.people import PersonChoice

Side = Literal["a", "b"]


class Pair(BaseModel):
    """Two people who may be the same one."""

    a: PersonChoice
    b: PersonChoice


class Merge(Pair):
    """An admin's yes to joining two records, and which detail to keep from each."""

    # From the comparison the admin looked at, so that a later change is not merged unseen.
    version: str
    name: Side = "a"
    mobile: Side = "a"
    email: Side = "a"
    address: Side = "a"
    # Needed only if both have an app login.
    login: Side | None = None


class Invite(BaseModel):
    """A login for someone who has a person record already."""

    email: EmailStr
    # Needed unless new members get a link by email.
    password: Annotated[str, StringConstraints(min_length=8, max_length=128)] | None = None


def _email(value: str) -> str:
    return value.strip().lower()


class NewLogin(BaseModel):
    """Input for `POST /register`.

    Without a `decision`, the login is created only if nobody similar is found.
    """

    username: Annotated[str, AfterValidator(_email)] = Field(..., min_length=3, max_length=255)
    firstname: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    lastname: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    mobile: Phone | None = None
    # Without one, the member gets an email with a link to choose their own.
    password: str | None = Field(None, min_length=8, max_length=128)

    # "same": attach the login to the person `same_as`.
    # "different": create a new person, who is none of `different_from`.
    # "later": create nothing yet, and keep this under possible duplicates.
    decision: Literal["same", "different", "later"] | None = None
    same_as: int | None = None
    # When the name was spelled differently: keep the one typed here?
    use_new_name: bool = True
    different_from: list[PersonChoice] = []
