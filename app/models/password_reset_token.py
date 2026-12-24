from datetime import datetime
import uuid

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.audit import AuditMixin


# ==============================================================================
# PasswordResetToken ORM Model (`public.password_reset_tokens`)
# ==============================================================================
class PasswordResetToken(AuditMixin, Base):
    """Stores hashed, single-use, time-bounded password-reset tokens.

    What it does:
        Maps the `password_reset_tokens` table used by `forgot-password` and
        `reset-password` flows so reset links can be expired, audited, and
        invalidated after first use.

    Usage:
        Created when issuing a reset link and checked/updated inside
        `app/services/password_reset.py`. Always hash incoming tokens before
        querying `token_hash`, and set `used_at` inside the same transaction
        that updates `userapp.password`.

    Maintenance note for graduates:
        - Never store raw/plaintext reset tokens in this table.
        - `ondelete="CASCADE"` removes pending tokens automatically if a `userapp`
          row is deleted.
        - Do not reuse this table for tenant invite links; keep invite-link
          revocation/jti tracking separate if one-time invites are ever needed.
    """

    __tablename__ = "password_reset_tokens"

    # Surrogate primary key (redundant `index=True` omitted since PK is indexed).
    token_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)

    # Owner account in `userapp`; indexed for fast lookup/cleanup by user.
    userid: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("userapp.userid", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Hex/digest hash of the emailed token (enforces uniqueness and replay safety).
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)

    # UTC expiration timestamp enforced before accepting a reset request.
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    # Non-null once consumed; prevents replaying an already-used reset link.
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Audit timestamp when the reset token was minted.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Optional IPv4/IPv6 audit trail from `Request.client.host`.
    requested_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)