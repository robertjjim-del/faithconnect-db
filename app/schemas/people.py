"""How an admin's choice of a person is sent."""

import uuid

from pydantic import BaseModel, model_validator


class PersonChoice(BaseModel):
    """One person from `GET /admin/people`. Send the id that the list gave."""

    party_id: int | None = None
    user_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _one_id(self):
        if (self.party_id is None) == (self.user_id is None):
            raise ValueError("send either party_id or user_id")
        return self
