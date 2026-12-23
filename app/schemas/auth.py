"""Pydantic request/response schemas for authentication and password recovery.

What this file is:
    API contract definitions (wire schemas) for the password-reset endpoints.
    These validate incoming JSON payloads and shape outgoing responses/OpenAPI
    docs—they are NOT SQLAlchemy ORM models and do not map to database tables.

Why this file is placed here:
    Keeps HTTP/validation contracts separated from PostgreSQL table models
    (which live in `app/models/`), while avoiding circular imports if routers,
    services, or tests share these shapes. If `app/api/auth.py` stays small and
    nothing else imports these classes, keeping them co-located in `auth.py` is
    also acceptable—just avoid duplicating them in both places.

How this is used:
    - Import `ForgotPasswordRequest` and `MessageResponse` in `POST /forgot-password`.
    - Import `ResetPasswordRequest` and `MessageResponse` in `POST /reset-password`.
    - Update field constraints here (for example, password length rules) so
      validation and generated API docs stay in sync.
"""

from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    """Input payload for creating a new member account.

    Used by POST /register and `app/create_admin.py`. `username` is typically
    the member's email address.
    """

    username: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    firstname: str = Field(..., min_length=1, max_length=100)
    lastname: str = Field(..., min_length=1, max_length=100)


class ForgotPasswordRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=255)


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=16)
    new_password: str = Field(..., min_length=8, max_length=128)


class MessageResponse(BaseModel):
    message: str