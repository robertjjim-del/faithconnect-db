"""Audit columns shared by every table."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime
from sqlalchemy.dialects.postgresql import UUID


class AuditMixin:
    """Who created the record, and who last changed it and when.

    The creation date is not here, because older tables name it differently.
    `createdby` and `lastupdatedby` hold a `userapp.userid`. They stay empty when
    nobody was signed in, for example when `app/create_admin.py` made the change.

    In raw SQL, set the same columns in the statement itself:
        INSERT: createdby = the signed-in user (createddate fills itself in)
        UPDATE: lastupdateddate = now(), lastupdatedby = the signed-in user
    """

    createdby = Column(UUID(as_uuid=True), nullable=True)
    lastupdateddate = Column(DateTime(timezone=True), nullable=True)
    lastupdatedby = Column(UUID(as_uuid=True), nullable=True)

    def mark_updated(self, user_id: uuid.UUID | None) -> None:
        """Record a change made now by this user."""
        self.lastupdateddate = datetime.now(timezone.utc)
        self.lastupdatedby = user_id
