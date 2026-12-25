"""Request schemas for services and rotas (`app/api/rota.py`)."""

from datetime import date
from typing import Annotated

from pydantic import BaseModel, StringConstraints, model_validator

from app.schemas.people import PersonChoice

Time = Annotated[str, StringConstraints(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]


class ServiceTime(BaseModel):
    start: Time
    end: Time

    @model_validator(mode="after")
    def _ends_later(self):
        if self.end <= self.start:
            raise ValueError("the end must be after the start")
        return self


class NewService(ServiceTime):
    """A service that takes place every week."""

    service_type_id: int
    day_id: int


class NewJob(BaseModel):
    activity_type_id: int


class StopJob(BaseModel):
    # The first date on which the job is no longer needed.
    from_date: date


class RotaPerson(PersonChoice):
    date: date
