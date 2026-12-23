"""Password-recovery service (token issuance, validation, and consumption).

What this file is:
    Business logic for `POST /forgot-password` and `POST /reset-password`.
    Coordinates `PasswordResetToken` persistence, SHA-256 token hashing, and
    outbound email delivery without exposing FastAPI HTTP details.

Why this file is placed here:
    Keeps single-use token lifecycles and transaction boundaries out of the
    router (`app/api/auth.py`) and keeps SMTP details inside `app/services/email.py`.

How this is used:
    - Call `request_password_reset(db, username, requested_ip)` to generate a
      short-lived reset token, invalidate earlier unused tokens, commit the
      record, and email the reset URL.
    - Call `confirm_password_reset(db, token, new_password)` to verify an
      unused, non-expired token, update `userapp.password`, and mark `used_at`.
"""

from datetime import datetime, timedelta, timezone
import hashlib
import os
import secrets
import uuid
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy.orm import Session

from app.core.logger import get_logger
from app.core.security import hash_password
from app.models.password_reset_token import PasswordResetToken
from app.models.user import User
from app.services.email import send_password_reset_email

# ==============================================================================
# Constants & Logger
# ==============================================================================
# Returned whether or not the account exists to prevent user enumeration.
GENERIC_RESPONSE = (
    "If an account exists for that username, a password reset link has been sent."
)

logger = get_logger(__name__)


# ==============================================================================
# Internal Helpers
# ==============================================================================
def _hash_token(raw_token: str) -> str:
    """Return the hex SHA-256 digest of a raw reset token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _to_uuid(value: uuid.UUID | str) -> uuid.UUID:
    """Normalize UUID strings and `uuid.UUID` instances into `uuid.UUID`."""
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def _parse_ttl_minutes() -> int:
    """Read reset-token TTL from env, falling back to 30 minutes if invalid."""
    raw = (os.getenv("RESET_TOKEN_EXPIRE_MINUTES") or "30").strip()
    try:
        minutes = int(raw)
        return minutes if minutes > 0 else 30
    except ValueError:
        logger.warning("Invalid RESET_TOKEN_EXPIRE_MINUTES=%r; using 30", raw)
        return 30


def _build_reset_url(base_url: str, raw_token: str) -> str:
    """Append `token` safely even if `base_url` already contains query params."""
    parts = urlsplit(base_url.strip())
    query_params = dict(parse_qsl(parts.query, keep_blank_values=True))
    query_params["token"] = raw_token
    return urlunsplit(parts._replace(query=urlencode(query_params)))


# ==============================================================================
# Public Service Functions
# ==============================================================================
def request_password_reset(
    db: Session,
    username: str,
    requested_ip: str | None = None,
) -> str:
    """Issue a one-time password-reset token and dispatch the recovery email.

    Maintenance note for graduates:
        - Tokens are stored only as SHA-256 hashes; raw tokens are never logged
          or persisted in `password_reset_tokens`.
        - Prior unused tokens for the same user are invalidated before inserting
          the replacement token.
    """
    normalized = (username or "").strip().lower()
    if not normalized:
        return GENERIC_RESPONSE

    user = db.query(User).filter(User.username.ilike(normalized)).first()
    if not user:
        return GENERIC_RESPONSE

    now = datetime.now(timezone.utc)
    user_uuid = _to_uuid(user.userid)
    ttl_minutes = _parse_ttl_minutes()
    raw_token = secrets.token_urlsafe(32)
    expires_at = now + timedelta(minutes=ttl_minutes)

    # Invalidate any prior unused tokens for this user before issuing a new one.
    db.query(PasswordResetToken).filter(
        PasswordResetToken.userid == user_uuid,
        PasswordResetToken.used_at.is_(None),
    ).update({"used_at": now})

    record = PasswordResetToken(
        userid=user_uuid,
        token_hash=_hash_token(raw_token),
        expires_at=expires_at,
        requested_ip=requested_ip,
    )
    db.add(record)
    db.commit()

    base_url = os.getenv(
        "RESET_LINK_BASE_URL", "http://127.0.0.1:8000/reset-password"
    )
    reset_url = _build_reset_url(base_url, raw_token)
    send_password_reset_email(to_email=user.username, reset_url=reset_url)

    return GENERIC_RESPONSE


def confirm_password_reset(
    db: Session,
    token: str,
    new_password: str,
    hash_password_fn=hash_password,
) -> None:
    """Validate a reset token, update the user's password hash, and consume it.

    Raises:
        ValueError: If the token is missing, unknown, expired, already used,
            or no matching user account exists.
    """
    cleaned_token = (token or "").strip()
    if not cleaned_token:
        raise ValueError("Invalid or expired reset token.")

    now = datetime.now(timezone.utc)
    token_hash = _hash_token(cleaned_token)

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

    # Update credential and consume the token in a single transaction.
    user.password = hash_password_fn(new_password)
    record.used_at = now
    db.commit()