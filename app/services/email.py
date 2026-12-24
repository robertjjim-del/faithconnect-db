"""Outbound email delivery helpers for account recovery flows.

What this file is:
    Thin SMTP transport wrapper responsible for sending password-reset links.
    It contains no FastAPI route logic, database sessions, or token-generation
    rules.

Why this file is placed here:
    Isolates external mail-server side effects (`smtplib`, environment variables,
    TLS handshakes) so services like `password_reset.py` stay easy to unit test
    without spinning up a real SMTP server.

How this is used:
    - Configure `SMTP_HOST`, `SMTP_PORT` (default `587`), `SMTP_USERNAME`,
      `SMTP_PASSWORD`, and `MAIL_FROM` in `.env` / deployment secrets.
    - Call `send_password_reset_email(to_email, reset_url)` from the password
      reset service after creating and hashing the reset token.
    - In local development with no `SMTP_HOST` set, it logs a dev notice
      instead of failing; in production, always set `SMTP_HOST` and `MAIL_FROM`.
"""

import os
import smtplib
import ssl
from email.message import EmailMessage

from app.core.logger import get_logger

# ==============================================================================
# Logger Setup
# ==============================================================================
logger = get_logger(__name__)


# ==============================================================================
# Email Delivery Functions
# ==============================================================================
def _parse_smtp_port() -> int:
    """Resolve and validate `SMTP_PORT` from the environment."""
    raw_port = (os.getenv("SMTP_PORT") or "587").strip()
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise ValueError(f"Invalid SMTP_PORT value: {raw_port!r}") from exc

    if not (1 <= port <= 65535):
        raise ValueError(f"SMTP_PORT out of range: {port}")
    return port


def can_send_email() -> bool:
    """Return False on Render without a mail server.

    On your own computer the link goes to the log instead, but the log of a
    hosted service is no place for a link that signs someone in.
    """
    return bool((os.getenv("SMTP_HOST") or "").strip()) or not os.getenv("RENDER")


def invites_by_email() -> bool:
    """Whether new members get a link to choose their password.

    Off unless INVITE_BY_EMAIL is true: the admin then types a password for them.
    """
    wanted = (os.getenv("INVITE_BY_EMAIL") or "").strip().lower() == "true"
    return wanted and can_send_email()


def send_password_reset_email(to_email: str, reset_url: str, ttl_minutes: int) -> None:
    """Send a password-reset link to `to_email` over encrypted SMTP.

    What it does:
        Builds a plain-text `EmailMessage` and delivers it over SMTP. Falls back
        to a local dev log message when `SMTP_HOST` is not configured.

    Usage:
        send_password_reset_email(
            to_email="member@example.com",
            reset_url="https://app.example.com/reset-password?token=...",
            ttl_minutes=30,
        )

    Maintenance note for graduates:
        - Port `465` uses TLS from the start. Every other port, such as `587`,
          is upgraded with STARTTLS.
        - Avoid logging raw `reset_url` query tokens in production environments
          where log aggregators are shared.
    """
    _send(
        to_email,
        "FaithConnect - Reset Your Password",
        "We received a request to reset your FaithConnect password.\n\n"
        f"Choose a new password here:\n{reset_url}\n\n"
        f"The link works once and expires in {ttl_minutes} minutes.\n\n"
        "If you did not request this, you can safely ignore this email.",
        reset_url,
    )


def send_invite_email(to_email: str, link: str, church: str, days: int) -> None:
    """Tell a new member about their login, with a link to choose a password."""
    _send(
        to_email,
        f"Your FaithConnect login for {' '.join(church.split())}",
        f"{church} made a FaithConnect login for you.\n\n"
        f"Choose your password here:\n{link}\n\n"
        f"The link works once and expires in {days} days. After that, open the app, tap "
        "Forgot Password and enter this email address to get a new one.\n\n"
        "You will then check your details, and choose what other members can see.\n\n"
        "If you did not expect this, please ask your church, or ignore this email.",
        link,
    )


def _send(to_email: str, subject: str, body: str, link: str) -> None:
    smtp_host = (os.getenv("SMTP_HOST") or "").strip()
    mail_from = (os.getenv("MAIL_FROM") or "noreply@example.com").strip()

    if not smtp_host:
        # Local/dev fallback so password-reset flows can be exercised offline.
        logger.info("[DEV EMAIL] To: %s | Reset link: %s", to_email, link)
        return

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = mail_from
    msg["To"] = to_email
    msg.set_content(body)

    port = _parse_smtp_port()
    username = os.getenv("SMTP_USERNAME")
    password = os.getenv("SMTP_PASSWORD")

    # Check the mail server's certificate, so the login and link stay private.
    tls = ssl.create_default_context()
    if port == 465:
        connection = smtplib.SMTP_SSL(smtp_host, port, timeout=15, context=tls)
    else:
        connection = smtplib.SMTP(smtp_host, port, timeout=15)
    with connection as server:
        if port != 465:
            server.starttls(context=tls)
        if username and password:
            server.login(username, password)
        server.send_message(msg)

    logger.info("Email dispatched to %s", to_email)
