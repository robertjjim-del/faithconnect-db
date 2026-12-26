"""Request/response schemas for the family directory (`app/api/directory.py`)."""

import re
import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, EmailStr, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


def _phone(value: str) -> str:
    value = " ".join(value.split())
    if not re.fullmatch(r"\+?[0-9 ()-]{7,20}", value):
        raise ValueError("not a phone number")
    return value


def _town(value: str) -> str:
    value = " ".join(value.split())
    if not 2 <= len(value) <= 80 or not any(c.isalpha() for c in value):
        raise ValueError("not a town")
    return value


def _postcode(value: str) -> str:
    """Empty is allowed here, because some countries have no postcodes."""
    value = " ".join(value.upper().split())
    if value and not re.fullmatch(r"[A-Z0-9][A-Z0-9 -]{2,9}", value):
        raise ValueError("not a postcode")
    return value


Phone = Annotated[str, AfterValidator(_phone)]


class Address(BaseModel):
    line: Text
    town: Annotated[str, AfterValidator(_town)]
    # A `countrycode` in `country_lookup`, such as "UK".
    country: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
    postcode: Annotated[str, AfterValidator(_postcode)]


class Details(BaseModel):
    """What is stored about a person, and which of it members may see."""

    mobile: Phone | None = None
    email: EmailStr | None = None
    address: Address | None = None
    is_listed: bool = False
    show_mobile: bool = False
    show_email: bool = False
    show_address: bool = False


class ChildChoice(BaseModel):
    party_id: int
    is_listed: bool


class ListingUpdate(Details):
    """A member's own choices, and their choices for their children under 18."""

    # Needed once, before an account can be listed.
    is_adult: bool = False
    children: list[ChildChoice] = []


class FamilyMemberDetails(Details):
    """Someone without an app login, as an admin or their family enters them."""

    first_name: Text
    last_name: Text
    is_under_18: bool = False
    # Who agreed is worked out: the person, or a parent for a child.
    how_agreed: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""
    agreed_date: date | None = None


Relationship = Literal[
    "husband", "wife", "child", "father", "mother", "brother", "sister", "other"
]
# For the relationship "other", such as "Grandmother".
RelationshipName = Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] | None


class NewFamilyMember(FamilyMemberDetails):
    relationship: Relationship
    relationship_name: RelationshipName = None
    # A member who gives no mobile or email for an adult has to say so.
    has_no_contact: bool = False


class LinkedFamilyMember(BaseModel):
    """Someone who has an app login already. They make their own choices."""

    relationship: Relationship
    relationship_name: RelationshipName = None
    user_id: uuid.UUID
    is_under_18: bool = Field(False, description="Only for a child")


class SharingChoice(BaseModel):
    """Whether a member agrees that a relative and they see each other's jobs."""

    is_sharing: bool


class Approval(BaseModel):
    """An admin's yes to someone added by a member."""

    # From the request the admin looked at, so that a later change is not approved unseen.
    changed_at: datetime
    # The login of this person, if they have one already.
    user_id: uuid.UUID | None = None
