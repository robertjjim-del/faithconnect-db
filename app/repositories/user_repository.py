# -*- coding: utf-8 -*-
"""
Created on Wed May 20 21:53:57 2026

@author: jsharon
"""

from app.models.user import User # replica of db tables for user

class UserRepository:

    def __init__(self, db):
        self.db = db #session passed here and used when the enhgines needs to talk to db

    def get_by_username(self, username: str):
        return self.db.query(User).filter(User.username == username).first()

    def create(self, user: User):
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user

    