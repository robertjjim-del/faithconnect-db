"""Password-recovery service (token issuance, validation, and consumption).

What this file is:
    Business logic for `POST /forgot-password` and `POST /reset-password`.
    Coordinates `PasswordResetToken` persistence, SHA-256 token hashing, and
    outbound email delivery without exposing FastAPI HTTP details.

Why this file is placed here:
    Keeps single-use token lifecycles and transaction boundaries out of the
    router (`app/api/auth.py`) and keeps SMTP details inside `app/services/email.py`.

How this is used:
    - Call `request_password_reset(db, username, send_later, requested_ip)` to
      generate a short-lived reset token, invalidate earlier unused tokens,
      commit the record, and queue the email with the reset URL.
    - Call `confirm_password_reset(db, token, new_password)` to verify an
      unused, non-expired token, update `userapp.password`, mark `used_at` and
      return the user, who can then be signed in.
"""

from collections.abc import Callable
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
from app.repositories.user_repository import UserRepository
from app.services.email import send_invite_email, send_password_reset_email

# ==============================================================================
# Constants & Logger
# ==============================================================================
# Returned whether or not the account exists to prevent user enumeration.
GENERIC_RESPONSE = (
    "If an account exists for that username, a password reset link has been sent."
)

INVALID_LINK = "This reset link is not valid or has expired. Please ask for a new one."

# How long a new member has to choose their first password.
INVITE_DAYS = 7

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


def _send_reset_email(to_email: str, reset_url: str, ttl_minutes: int) -> None:
    """Send the email, and log a failure. It runs after the response has gone out."""
    try:
        send_password_reset_email(to_email, reset_url, ttl_minutes)
    except (OSError, ValueError):  # smtplib errors are OSErrors
        logger.exception("Could not send the password reset email. Check the SMTP settings")


def _send_invite(to_email: str, link: str, church: str) -> None:
    """Like `_send_reset_email`, for a new member."""
    try:
        send_invite_email(to_email, link, church, INVITE_DAYS)
    except (OSError, ValueError):
        logger.exception("Could not send the invitation email. Check the SMTP settings")


# ==============================================================================
# Public Service Functions
# ==============================================================================
def request_password_reset(
    db: Session,
    username: str,
    send_later: Callable[..., None],
    requested_ip: str | None = None,
) -> str:
    """Issue a one-time password-reset token and dispatch the recovery email.

    Maintenance note for graduates:
        - Tokens are stored only as SHA-256 hashes; raw tokens are never logged
          or persisted in `password_reset_tokens`.
        - Prior unused tokens for the same user are invalidated before inserting
          the replacement token.
        - `send_later` is `BackgroundTasks.add_task`. Sending after the response
          keeps the reply equally fast, and equally successful, for accounts
          that exist and accounts that do not.
    """
    user = UserRepository(db).get_by_username(username)
    if not user or not user.is_active:
        return GENERIC_RESPONSE

    ttl_minutes = _parse_ttl_minutes()
    reset_url = _new_link(db, user, ttl_minutes, requested_ip)
    db.commit()
    send_later(_send_reset_email, user.username, reset_url, ttl_minutes)

    return GENERIC_RESPONSE


def invite(db: Session, user: User, church: str) -> Callable[[], None]:
    """Make a link with which a new member chooses their first password.

    It is an ordinary reset link that works for longer. Does not commit. Call the
    function it returns, to send the email, after the commit and the response.
    """
    link = _new_link(db, user, INVITE_DAYS * 24 * 60)
    return lambda: _send_invite(user.username, link, church)


def _new_link(db: Session, user: User, ttl_minutes: int, requested_ip: str | None = None) -> str:
    """Store a new token and return the link with it. Does not commit."""
    now = datetime.now(timezone.utc)
    user_uuid = _to_uuid(user.userid)
    raw_token = secrets.token_urlsafe(32)

    # Invalidate any prior unused tokens for this user before issuing a new one.
    db.query(PasswordResetToken).filter(
        PasswordResetToken.userid == user_uuid,
        PasswordResetToken.used_at.is_(None),
    ).update({"used_at": now, "lastupdateddate": now})
    db.add(PasswordResetToken(
        userid=user_uuid,
        token_hash=_hash_token(raw_token),
        expires_at=now + timedelta(minutes=ttl_minutes),
        requested_ip=requested_ip,
    ))
    db.flush()

    # Render sets RENDER_EXTERNAL_URL to the service's own web address.
    app_url = os.getenv("RENDER_EXTERNAL_URL") or "http://127.0.0.1:8550"
    base_url = os.getenv("RESET_LINK_BASE_URL") or f"{app_url}/reset-password"
    return _build_reset_url(base_url, raw_token)


def confirm_password_reset(
    db: Session,
    token: str,
    new_password: str,
) -> User:
    """Validate a reset token, update the user's password hash, and consume it.

    Returns the user, so the caller can sign them in.

    Raises:
        ValueError: If the token is missing, unknown, expired, already used,
            or the account no longer exists or is disabled.
    """
    cleaned_token = (token or "").strip()
    if not cleaned_token:
        raise ValueError(INVALID_LINK)

    now = datetime.now(timezone.utc)
    token_hash = _hash_token(cleaned_token)

    record = (
        db.query(PasswordResetToken)
        .filter(
            PasswordResetToken.token_hash == token_hash,
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.expires_at > now,
        )
        # Two requests with the same link must not both succeed.
        .with_for_update()
        .first()
    )
    if not record:
        raise ValueError(INVALID_LINK)

    user = UserRepository(db).get_by_id(record.userid)
    if not user or not user.is_active:
        raise ValueError(INVALID_LINK)

    # Update credential and consume the token in a single transaction.
    user.password = hash_password(new_password)
    user.mark_updated(user.userid)
    record.used_at = now
    record.mark_updated(user.userid)
    db.commit()
    return user
