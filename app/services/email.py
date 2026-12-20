import os
import smtplib
from email.message import EmailMessage


def send_password_reset_email(to_email: str, reset_url: str) -> None:
    smtp_host = os.getenv("SMTP_HOST")
    mail_from = os.getenv("MAIL_FROM", "noreply@example.com")

    if not smtp_host:
        print(f"[DEV EMAIL] To: {to_email} | Reset link: {reset_url}")
        return

    msg = EmailMessage()
    msg["Subject"] = "FaithConnect - Reset Your Password"
    msg["From"] = mail_from
    msg["To"] = to_email
    msg.set_content(
        "We received a request to reset your FaithConnect password.\n\n"
        f"Reset your password using this link (expires soon): {reset_url}\n\n"
        "If you did not request this, you can safely ignore this email."
    )

    port = int(os.getenv("SMTP_PORT", "587"))
    username = os.getenv("SMTP_USERNAME")
    password = os.getenv("SMTP_PASSWORD")

    with smtplib.SMTP(smtp_host, port, timeout=15) as server:
        server.starttls()
        if username and password:
            server.login(username, password)
        server.send_message(msg)