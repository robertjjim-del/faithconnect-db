# -*- coding: utf-8 -*-
"""
Created on Wed May 20 21:55:17 2026

@author: jsharon
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.db.session import get_db
from app.services.auth_service import AuthService
from app.core.logger import get_logger

router = APIRouter()
logger = get_logger("app.api.auth")

logger.info("calling auth.py")

# -----------------------
# DB Dependency
# -----------------------


# -----------------------
# REQUEST MODELS
# -----------------------

class RegisterRequest(BaseModel):
    username: str
    password: str
    firstname: str
    lastname: str


class LoginRequest(BaseModel):
    username: str
    password: str

# -----------------------
# REGISTER
# -----------------------

@router.post("/register")
def register(request: RegisterRequest, db=Depends(get_db)):

    logger.info("REGISTER API HIT")
    service = AuthService(db)

    try:
        user = service.register(request)
        return {
            "message": "Register Success",
            "user": {
                "userid": user.userid,
                "username": user.username
            }
        }

    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# -----------------------
# LOGIN
# -----------------------

@router.post("/login")
def login(request: LoginRequest, db=Depends(get_db)):

    service = AuthService(db)

    result = service.login(request.username, request.password)

    if not result:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    return result