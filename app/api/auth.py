# -*- coding: utf-8 -*-
"""
Created on Wed May 20 21:55:17 2026

@author: jsharon
"""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.core.logger import get_logger
from app.core.security import hash_password
from app.db.session import get_db
from app.services.auth_service import AuthService
from app.services.password_reset import (
    confirm_password_reset,
    request_password_reset,
)

router = APIRouter()
logger = get_logger("app.api.auth")

logger.info("calling auth.py")

# -----------------------
# REQUEST / RESPONSE MODELS
# -----------------------


class RegisterRequest(BaseModel):
    username: str
    password: str
    firstname: str
    lastname: str


class LoginRequest(BaseModel):
    username: str
    password: str


class ForgotPasswordRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=255)


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=16)
    new_password: str = Field(..., min_length=8, max_length=128)


class MessageResponse(BaseModel):
    message: str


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
                "username": user.username,
            },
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


# -----------------------
# FORGOT PASSWORD
# -----------------------


@router.post("/forgot-password", response_model=MessageResponse)
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db=Depends(get_db),
):
    client_ip = request.client.host if request.client else None
    message = request_password_reset(
        db=db,
        username=payload.username,
        requested_ip=client_ip,
    )
    return MessageResponse(message=message)


# -----------------------
# RESET PASSWORD
# -----------------------


@router.post("/reset-password", response_model=MessageResponse)
def reset_password(payload: ResetPasswordRequest, db=Depends(get_db)):
    try:
        confirm_password_reset(
            db=db,
            token=payload.token,
            new_password=payload.new_password,
            hash_password_fn=hash_password,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return MessageResponse(message="Password has been reset. You can now log in.")