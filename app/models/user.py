# -*- coding: utf-8 -*-
"""
Created on Wed May 20 21:45:49 2026

@author: jsharon
"""

from sqlalchemy import Column, String, DateTime
from app.db.base import Base

class User(Base):
    __tablename__ = "userapp"

    userid = Column(String, primary_key=True)
    username = Column(String, unique=True, index=True)
    password = Column(String)

    firstname = Column(String)
    lastname = Column(String)

    status = Column(String)

    createdate = Column(DateTime)
    lastlogindate = Column(DateTime)