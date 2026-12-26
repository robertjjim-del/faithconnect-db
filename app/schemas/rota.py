"""Request schemas for services and rotas (`app/api/rota.py`)."""

from datetime import date
from typing import Annotated, Self

from pydantic import AfterValidator, BaseModel, Field, StringConstraints, model_validator

from app.schemas.people import PersonChoice

Time = Annotated[str, StringConstraints(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]
# A name of the church's own, such as Christmas Service. Empty means none.
ServiceName = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=60), AfterValidator(lambda v: v or None)
]


class ServiceTime(BaseModel):
    """An end earlier than the start is on the next day, such as 23:00 to 00:15."""

    start: Time
    end: Time

    @model_validator(mode="after")
    def _sensible_length(self) -> Self:
        if self.end == self.start:
            raise ValueError("the end must be after the start")
        if self.end < self.start and _minutes(self.end) + 24 * 60 - _minutes(self.start) > 12 * 60:
            raise ValueError("a service that ends the next day can last 12 hours at most")
        return self


class ServiceChange(ServiceTime):
    # Left out, the name stays as it is.
    name: ServiceName | None = None


class ServiceDate(ServiceTime):
    date: date


class NewService(BaseModel):
    """A special service on each of these dates, or one that repeats every week."""

    service_type_id: int
    # Left out, the service has the name of its type.
    name: ServiceName | None = None
    every_week: bool = False
    # With `every_week`, the one date is the first time it takes place.
    dates: list[ServiceDate] = Field(min_length=1, max_length=60)

    @model_validator(mode="after")
    def _dates_fit(self) -> Self:
        if self.every_week and len(self.dates) > 1:
            raise ValueError("a weekly service has one first date")
        if len({d.date for d in self.dates}) < len(self.dates):
            raise ValueError("a date can be chosen once")
        return self


def _minutes(time: str) -> int:
    return int(time[:2]) * 60 + int(time[3:])


class NewJob(BaseModel):
    activity_type_id: int


class JobChange(BaseModel):
    # Whether someone under 18 can be chosen for the job.
    open_to_under_18s: bool


class Answer(BaseModel):
    """What a parent says to a job for their child."""

    is_accepted: bool


class StopJob(BaseModel):
    # The first date on which the job is no longer needed.
    from_date: date


class RotaPerson(PersonChoice):
    date: date
