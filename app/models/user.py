from app.db.base import Base  # or app.database / app.core.db
"""
Created on Wed May 20 21:45:49 2026

@author: jsharon
"""

import uuid
from sqlalchemy import Column, DateTime, String, func
from sqlalchemy.dialects.postgresql import UUID

from app.db.base import Base  # <-- update to your actual Base module


class User(Base):
    __tablename__ = "userapp"

    userid = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    username = Column(String, unique=True, index=True, nullable=False)
    password = Column(String, nullable=False)  # stores password hash

    firstname = Column(String)
    lastname = Column(String)

    status = Column(String)

    createdate = Column(DateTime(timezone=True), server_default=func.now())
    lastlogindate = Column(DateTime(timezone=True), nullable=True)