from datetime import datetime, timedelta, timezone
import hashlib
import os
import secrets
import uuid
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.password_reset_token import PasswordResetToken
from app.models.user import User
from app.services.email import send_password_reset_email

GENERIC_RESPONSE = (
    "If an account exists for that username, a password reset link has been sent."
)


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _to_uuid(value) -> uuid.UUID:
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def request_password_reset(
    db: Session,
    username: str,
    requested_ip: str | None = None,
) -> str:
    normalized = username.strip().lower()
    user = db.query(User).filter(User.username.ilike(normalized)).first()

    if not user:
        return GENERIC_RESPONSE

    user_uuid = _to_uuid(user.userid)
    ttl_minutes = int(os.getenv("RESET_TOKEN_EXPIRE_MINUTES", "30"))
    raw_token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)

    # Invalidate any prior unused tokens for this user
    db.query(PasswordResetToken).filter(
        PasswordResetToken.userid == user_uuid,
        PasswordResetToken.used_at.is_(None),
    ).update({"used_at": datetime.now(timezone.utc)})

    record = PasswordResetToken(
        userid=user_uuid,
        token_hash=_hash_token(raw_token),
        expires_at=expires_at,
        requested_ip=requested_ip,
    )
    db.add(record)
    db.commit()

    base_url = os.getenv("RESET_LINK_BASE_URL", "http://127.0.0.1:8000/reset-password")
    reset_url = f"{base_url}?token={raw_token}"
    send_password_reset_email(to_email=user.username, reset_url=reset_url)

    return GENERIC_RESPONSE


def confirm_password_reset(
    db: Session,
    token: str,
    new_password: str,
    hash_password_fn=hash_password,
) -> None:
    now = datetime.now(timezone.utc)
    token_hash = _hash_token(token.strip())

    record = (
        db.query(PasswordResetToken)
        .filter(
            PasswordResetToken.token_hash == token_hash,
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.expires_at > now,
        )
        .first()
    )
    if not record:
        raise ValueError("Invalid or expired reset token.")

    user = db.query(User).filter(User.userid == _to_uuid(record.userid)).first()
    if not user:
        raise ValueError("Account not found.")

    user.password = hash_password_fn(new_password)
    record.used_at = now
    db.commit()