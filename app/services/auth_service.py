# -*- coding: utf-8 -*-
"""
Created on Wed May 20 21:54:56 2026

@author: jsharon
"""

import uuid
from datetime import datetime

from app.repositories.user_repository import UserRepository
from app.core.security import hash_password, verify_password, create_token
from app.models.user import User
from app.core.logger import get_logger

logger = get_logger("app.services.auth")


class AuthService:

    logger.info("SERVICE:  started")

    def __init__(self, db):
        self.repo = UserRepository(db)

    def register(self, varRegisterRequest):

        if self.repo.get_by_username(varRegisterRequest.username):
            raise Exception("Username already exists")

        user = User(
            userid=str(uuid.uuid4()),
            username=varRegisterRequest.username,
            password=hash_password(varRegisterRequest.password),
            firstname=varRegisterRequest.firstname,
            lastname=varRegisterRequest.lastname,
            status="active",
            createdate=datetime.utcnow(),
            lastlogindate=datetime.utcnow()
        )

        return self.repo.create(user)


    def login(self, username, password):

        user = self.repo.get_by_username(username)

        if not user:
            return None

        if not verify_password(password, user.password):
            return None

        token = create_token({
            "userid": str(user.userid),
            "username": user.username,
        })

        return {"user": user, "token": token}