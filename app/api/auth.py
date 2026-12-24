# -*- coding: utf-8 -*-
"""Authentication and password-recovery API routes.

Created on Wed May 20 21:55:17 2026
@author: jsharon
"""

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.logger import get_logger
from app.core.rate_limit import (
    login_by_address,
    login_by_user,
    reset_email_by_address,
    reset_email_by_user,
)
from app.db.session import get_db
from app.schemas.auth import RegisterRequest
from app.services.auth_service import AccountDisabledError, AuthService
from app.services.email import can_send_email
from app.services.password_reset import (
    confirm_password_reset,
    request_password_reset,
)

# ==============================================================================
# Router & Logger Setup
# ==============================================================================
# Single router instance for authentication and password-reset endpoints.
# Tagged as "auth" so Swagger (/docs) groups them clearly away from tenant routes.
router = APIRouter(tags=["auth"])
logger = get_logger("app.api.auth")


def _client_address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


# ==============================================================================
# Request / Response Schemas (Pydantic Contracts)
# ==============================================================================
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
def register(
    request: RegisterRequest,
    admin_user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Register a new user account via AuthService. Admins only.

    What it does:
        Delegates user creation (hashing, duplicate checks, persistence) to
        `AuthService.register` and returns only safe public identifiers. The new
        user joins the admin's own church as an ordinary member. The church comes
        from the admin's membership in the database, never from the request.

    Usage:
        POST /register
        Header: Authorization: Bearer <admin token from /login>
        Body: {"username": "...", "password": "...", "firstname": "...", "lastname": "..."}
        To create the first admin, run `python -m app.create_admin`.
    """
    logger.info(
        "Register endpoint called for username=%s by admin userid=%s",
        request.username,
        admin_user["user_id"],
    )
    service = AuthService(db)

    try:
        user = service.register(
            request,
            tenant_id=admin_user["tenant_id"],
            created_by=admin_user["user_id"],
        )
        return {
            "message": "Register Success",
            "user": {
                "userid": user.userid,
                "username": user.username,
            },
            "tenant_id": admin_user["tenant_id"],
            "tenant_name": admin_user["tenant_name"],
        }
    except ValueError as exc:
        logger.warning("Registration failed for username=%s: %s", request.username, exc)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post("/login")
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Authenticate a user and return a session token/login payload.

    What it does:
        Validates credentials via `AuthService.login`. Returns HTTP 401 if the
        username/password pair is invalid, HTTP 403 if the account is disabled,
        and HTTP 429 after too many wrong passwords. The response includes `role` so the app can show admin screens,
        and the church, person and role names shown on the home screen.

    Usage:
        POST /login
        Body: {"username": "member@example.com", "password": "temporary-password"}
    """
    username = payload.username.strip().lower()
    address = _client_address(request)
    # Counted before the check, so that many tries at once cannot slip through.
    login_by_address.add(address)
    login_by_user.add(username)

    service = AuthService(db)
    try:
        result = service.login(username, payload.password)
    except AccountDisabledError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is disabled. Please contact your church admin.",
        ) from exc

    if not result:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Wrong username or password.",
        )

    login_by_address.take_back(address)
    login_by_user.clear(username)
    return result


# ==============================================================================
# Password Recovery Endpoints
# ==============================================================================
@router.post("/forgot-password", response_model=MessageResponse)
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """Initiate a password-reset email for the requested account.

    What it does:
        Limits how often this can be asked, then delegates token generation +
        SMTP delivery to `request_password_reset`. The limit counts accounts
        that do not exist too, so it does not reveal which ones do.

    Usage:
        POST /forgot-password
        Body: {"username": "member@example.com"}
    """
    if not can_send_email():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Password reset emails are not switched on yet. Please contact your church admin.",
        )

    address = _client_address(request)
    reset_email_by_address.add(address)
    reset_email_by_user.add(payload.username.strip().lower())
    message = request_password_reset(
        db=db,
        username=payload.username,
        send_later=background_tasks.add_task,
        requested_ip=address,
    )
    return MessageResponse(message=message)


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    """Complete a password reset using a valid reset token, and sign the user in.

    What it does:
        Verifies the reset token and updates the user's hashed password via
        `confirm_password_reset`. Returns the same response as POST /login, so
        the app can open the home screen, or HTTP 400 on invalid/expired tokens.

    Usage:
        POST /reset-password
        Body: {"token": "<token-from-email>", "new_password": "new-strong-password"}
    """
    try:
        user = confirm_password_reset(
            db=db,
            token=payload.token,
            new_password=payload.new_password,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    # Someone locked out by wrong passwords can sign in again with the new one.
    login_by_user.clear(user.username)
    return AuthService(db).start_session(user)
