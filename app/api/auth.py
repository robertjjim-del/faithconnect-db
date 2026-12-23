# -*- coding: utf-8 -*-
"""Authentication and password-recovery API routes.

Created on Wed May 20 21:55:17 2026
@author: jsharon
"""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.logger import get_logger
from app.core.security import create_token, hash_password
from app.db.session import get_db
from app.services.auth_service import AuthService
from app.services.password_reset import (
    confirm_password_reset,
    request_password_reset,
)
from app.services.roles import get_user_tenant_role

# ==============================================================================
# Router & Logger Setup
# ==============================================================================
# Single router instance for authentication and password-reset endpoints.
# Tagged as "auth" so Swagger (/docs) groups them clearly away from tenant routes.
router = APIRouter(tags=["auth"])
logger = get_logger("app.api.auth")


# ==============================================================================
# Request / Response Schemas (Pydantic Contracts)
# ==============================================================================
class RegisterRequest(BaseModel):
    """Input payload for creating a new member account.

    Usage:
        Sent as JSON body to POST /register. In our onboarding flow, `username`
        is typically the member's email address.
    """

    username: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    firstname: str = Field(..., min_length=1, max_length=100)
    lastname: str = Field(..., min_length=1, max_length=100)


class LoginRequest(BaseModel):
    """Credentials payload for signing in.

    Usage:
        Sent as JSON body to POST /login.
    """

    username: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class ForgotPasswordRequest(BaseModel):
    """Payload to trigger a password-reset email.

    Usage:
        Sent as JSON body to POST /forgot-password with the account username/email.
    """

    username: str = Field(..., min_length=3, max_length=255)


class ResetPasswordRequest(BaseModel):
    """Payload to complete a password reset using the emailed token.

    Usage:
        Sent as JSON body to POST /reset-password. The token is checked for
        minimum length before hitting the database/service layer.
    """

    token: str = Field(..., min_length=16)
    new_password: str = Field(..., min_length=8, max_length=128)


class MessageResponse(BaseModel):
    """Standard single-message response for status/confirmation endpoints."""

    message: str


# ==============================================================================
# Registration & Login Endpoints
# ==============================================================================
@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(request: RegisterRequest, db: Session = Depends(get_db)):
    """Register a new user account via AuthService.

    What it does:
        Delegates user creation (hashing, duplicate checks, persistence) to
        `AuthService.register` and returns only safe public identifiers.

    Usage:
        POST /register
        Body: {"username": "...", "password": "...", "firstname": "...", "lastname": "..."}
    """
    logger.info("Register endpoint called for username=%s", request.username)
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
    except Exception as exc:
        logger.warning("Registration failed for username=%s: %s", request.username, exc)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post("/login")
def login(request: LoginRequest, db: Session = Depends(get_db)):
    """Authenticate a user and return a session token/login payload.

    What it does:
        Validates credentials via `AuthService.login`. Returns HTTP 401 if the
        username/password pair is invalid. Defensively strips any accidental
        `password` field before returning the response.

    Usage:
        POST /login
        Body: {"username": "member@example.com", "password": "temporary-password"}
    """
    service = AuthService(db)
    result = service.login(request.username, request.password)

    if not result:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        )

    # Defensive guard: never echo password values back to API clients.
    if isinstance(result, dict) and "password" in result:
        result = {k: v for k, v in result.items() if k != "password"}

    return result


# ==============================================================================
# Password Recovery Endpoints
# ==============================================================================
@router.post("/forgot-password", response_model=MessageResponse)
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Initiate a password-reset email for the requested account.

    What it does:
        Captures the caller's IP for audit/rate-limiting context and delegates
        token generation + SMTP delivery to `request_password_reset`.

    Usage:
        POST /forgot-password
        Body: {"username": "member@example.com"}
    """
    client_ip = request.client.host if request.client else None
    message = request_password_reset(
        db=db,
        username=payload.username,
        requested_ip=client_ip,
    )
    return MessageResponse(message=message)


@router.post("/reset-password", response_model=MessageResponse)
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    """Complete a password reset using a valid reset token.

    What it does:
        Verifies the reset token and updates the user's hashed password via
        `confirm_password_reset`. Returns HTTP 400 on invalid/expired tokens.

    Usage:
        POST /reset-password
        Body: {"token": "<token-from-email>", "new_password": "new-strong-password"}
    """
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


# ==============================================================================
# Token Helper
# ==============================================================================
def issue_login_token(db: Session, user) -> dict:
    """Build and sign a Bearer JWT containing the user's tenant and role claims.

    What it does:
        Looks up the user's tenant membership via `get_user_tenant_role` and
        encodes a JWT with `sub`, `userid`, `username`, `tid`, `role`, and
        `role_name` using `app.core.security.create_token`.

    Usage:
        Called after successful credential verification (e.g., inside
        AuthService) to produce `{"access_token": "...", "token_type": "bearer"}`.
    """
    user_id = str(user.userid)
    membership = get_user_tenant_role(db, user_id=user_id)

    payload = {
        "sub": user_id,
        "userid": user_id,
        "username": user.email,
        "tid": membership["tenant_id"],
        "role": membership["role"],          # "admin" for "Platform Admin"
        "role_name": membership["role_name"],
    }
    token = create_token(payload)
    return {"access_token": token, "token_type": "bearer"}