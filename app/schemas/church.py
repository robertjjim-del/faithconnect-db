"""Request schema for the church details (`app/api/church.py`)."""

import re
from datetime import date
from typing import Annotated

from pydantic import AfterValidator, BaseModel, EmailStr, Field, StringConstraints

from app.schemas.directory import Address, _phone

Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]


def _website(value: str) -> str:
    value = value.strip()
    if not re.match(r"https?://", value, re.IGNORECASE):
        value = f"https://{value}"
    if not re.fullmatch(r"https?://[^\s/.]+(\.[^\s/.]+)+(/\S*)?", value, re.IGNORECASE):
        raise ValueError("not a website")
    return value


def _not_in_the_future(value: int) -> int:
    if value > date.today().year:
        raise ValueError("in the future")
    return value


class ChurchDetails(BaseModel):
    religion_id: int
    denomination_id: int | None = None
    founded: Annotated[int, Field(ge=1), AfterValidator(_not_in_the_future)] | None = None
    charity_number: Short = ""
    email: EmailStr | None = None
    phone: Annotated[str, AfterValidator(_phone)] | None = None
    website: Annotated[str, AfterValidator(_website)] | None = None
    address: Address | None = None
    vision: Long = ""
    mission: Long = ""
    statement_of_faith: Long = ""
