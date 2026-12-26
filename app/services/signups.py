"""People who register themselves with their church's QR code.

1. An admin turns the code on. It opens the app at `/join/<code>`.
2. Someone enters their details. If the app can send email, they also enter a number
   that was sent to their address, which proves that it is theirs.
3. They wait in `userapp_request`. An admin approves or declines them. Someone who has a
   login at another church keeps it, with its password, and it then opens both churches.

Until an email address is confirmed nothing is stored here: the details travel in a signed
ticket, which the person's browser keeps. The hashed password in it is encrypted. Nobody
who registers is told whether a person or an email is known already.
"""

import base64
import hashlib
import hmac
import re
import secrets
import smtplib
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from cryptography.fernet import Fernet
from email_validator import EmailNotValidError, validate_email
from jose import JWTError, jwt
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.logger import get_logger
from app.core.security import ALGORITHM, SECRET_KEY, create_token, hash_password
from app.schemas.duplicates import NewLogin
from app.schemas.signups import Approval, SignUp
from app.services import duplicates, email, logins
from app.services.errors import NotFoundError, RefusedError
from app.services.matching import Identity

logger = get_logger(__name__)

# Letters and digits that nobody mixes up when they type the address.
LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"
TICKET_MINUTES = 15
TICKET = "join"
# More than any church has in one day. It stops someone from filling the list.
MOST_WAITING = 500
BAD_EMAIL = "Please enter a valid email address."
_cipher = Fernet(base64.urlsafe_b64encode(
    hashlib.sha256(f"{TICKET}|{SECRET_KEY}".encode()).digest()))


# ==============================================================================
# The church's code, for admins
# ==============================================================================
def join_code(db: Session, tenant_id: str) -> dict[str, Any]:
    row = db.execute(
        text(
            "SELECT tenantname AS church, joincode AS code, joinopen AS is_open "
            "FROM public.tenant WHERE tenantid = CAST(:id AS uuid)"
        ),
        {"id": tenant_id},
    ).mappings().one()
    # Without an address of its own, the app uses the one that the admin has open.
    return {**row, "app_url": email.app_url(), "confirms_email": email.has_mail_server()}


def set_open(db: Session, tenant_id: str, by: str, is_open: bool) -> dict[str, Any]:
    if is_open and join_code(db, tenant_id)["code"] is None:
        _save_new_code(db, tenant_id, by)
    db.execute(
        text(
            "UPDATE public.tenant SET joinopen = :is_open, lastupdateddate = now(), "
            "lastupdatedby = CAST(:by AS uuid) WHERE tenantid = CAST(:id AS uuid)"
        ),
        {"is_open": is_open, "by": by, "id": tenant_id},
    )
    db.commit()
    return join_code(db, tenant_id)


def replace_code(db: Session, tenant_id: str, by: str) -> dict[str, Any]:
    """Make a new code. The old one stops working at once."""
    _save_new_code(db, tenant_id, by)
    db.commit()
    return join_code(db, tenant_id)


def _save_new_code(db: Session, tenant_id: str, by: str) -> None:
    slug = db.execute(
        text("SELECT slug FROM public.tenant WHERE tenantid = CAST(:id AS uuid) FOR UPDATE"),
        {"id": tenant_id},
    ).scalar()
    name = re.sub(r"[^a-z0-9]+", "-", slug.lower()).strip("-")[:40]
    ending = "".join(secrets.choice(LETTERS) for _ in range(8))
    db.execute(
        text(
            "UPDATE public.tenant SET joincode = :code, lastupdateddate = now(), "
            "lastupdatedby = CAST(:by AS uuid) WHERE tenantid = CAST(:id AS uuid)"
        ),
        {"code": f"{name}-{ending}".lstrip("-"), "by": by, "id": tenant_id},
    )


# ==============================================================================
# Registering, for anyone with the code
# ==============================================================================
def church_with(db: Session, code: str) -> dict[str, Any]:
    church = db.execute(
        text(
            "SELECT tenantid::text AS tenant_id, tenantname AS name FROM public.tenant "
            "WHERE joincode = :code AND joinopen AND statusid = 1"
        ),
        {"code": code.strip().lower()},
    ).mappings().first()
    if church is None:
        raise NotFoundError(
            "This code does not work any more. Please ask your church for a new one."
        )
    return dict(church)


def sign_up(db: Session, code: str, new: SignUp) -> dict[str, Any]:
    """Send the number to confirm, or put them on the admin's list if there is no email."""
    church = church_with(db, code)
    _check_email(new.email)
    hashed = hash_password(new.password)
    if not email.has_mail_server():
        _put_on_list(db, church["tenant_id"], _details(new), hashed, is_confirmed=False)
        return {"status": "waiting", "email_confirmed": False}

    number = f"{secrets.randbelow(10**6):06}"
    has_login, is_member = _login_of(db, church["tenant_id"], new.email)
    # Give the connection back before waiting for the mail server.
    db.rollback()
    try:
        if is_member:
            email.send_known_login_email(new.email, church["name"])
        else:
            email.send_join_number_email(new.email, church["name"], number, TICKET_MINUTES, has_login)
    except smtplib.SMTPRecipientsRefused as exc:
        raise RefusedError(BAD_EMAIL) from exc
    except (OSError, ValueError) as exc:
        logger.exception("Could not send the code to confirm an email. Check the SMTP settings")
        raise RefusedError(
            "We could not send an email just now. Please try again in a few minutes."
        ) from exc
    salt = secrets.token_hex(16)
    ticket = create_token(
        {
            "purpose": TICKET, "church": church["tenant_id"], "new": _details(new),
            "password": _cipher.encrypt(hashed.encode()).decode(), "salt": salt,
            "check": _check_of(salt, new.email, "" if is_member else number),
        },
        timedelta(minutes=TICKET_MINUTES),
    )
    return {"status": "check_email", "ticket": ticket}


def email_in(ticket: str) -> str:
    """The email address in a ticket, to limit how many numbers are tried for it."""
    return _read(ticket)["new"]["email"]


def confirm(db: Session, code: str, ticket: str, number: str) -> dict[str, Any]:
    church = church_with(db, code)
    claims = _read(ticket)
    if claims["church"] != church["tenant_id"]:
        raise RefusedError("This code is for another church. Please register again.")
    new = claims["new"]
    if not hmac.compare_digest(claims["check"], _check_of(claims["salt"], new["email"], number)):
        raise RefusedError("That is not the code in the email. Please check it and try again.")
    hashed = _cipher.decrypt(claims["password"]).decode()
    _put_on_list(db, church["tenant_id"], new, hashed, is_confirmed=True)
    # The address is theirs, so they may know. Anyone else is never told.
    has_login, _ = _login_of(db, church["tenant_id"], new["email"])
    return {"status": "waiting", "email_confirmed": True, "has_login": has_login}


def _details(new: SignUp) -> dict[str, Any]:
    return new.model_dump(include={"firstname", "lastname", "email", "mobile"})


def _read(ticket: str) -> dict[str, Any]:
    try:
        claims = jwt.decode(ticket, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError as exc:
        raise RefusedError("This code has expired. Please ask for a new one.") from exc
    if claims.get("purpose") != TICKET:
        raise RefusedError("This code has expired. Please ask for a new one.")
    return claims


def _check_of(salt: str, address: str, number: str) -> str:
    """Lets the ticket prove the number without giving it away."""
    return hmac.new(
        SECRET_KEY.encode(), f"{TICKET}|{salt}|{address}|{number}".encode(), hashlib.sha256
    ).hexdigest()


def _check_email(address: str) -> None:
    """Refuse an address that is written wrong, or whose domain takes no email.

    If the domain can't be looked up just now, the address is accepted.
    """
    try:
        validate_email(address, check_deliverability=True, timeout=4)
    except EmailNotValidError as exc:
        raise RefusedError(BAD_EMAIL) from exc


def _login_of(db: Session, tenant_id: str, address: str) -> tuple[bool, bool]:
    """Whether this email has a login, and whether that login opens this church."""
    row = db.execute(
        text(
            "SELECT EXISTS (SELECT 1 FROM public.user_tenants ut WHERE ut.userid = u.userid "
            "AND ut.tenantid = CAST(:tenant_id AS uuid)) "
            "FROM public.userapp u WHERE lower(u.username) = :address"
        ),
        {"address": address, "tenant_id": tenant_id},
    ).first()
    return row is not None, row is not None and row[0]


def _put_on_list(
    db: Session, tenant_id: str, new: dict[str, Any], hashed: str, is_confirmed: bool
) -> None:
    """Without a confirmed email, nobody can replace what is on the list already."""
    waiting = db.execute(
        text(
            "SELECT count(*) FROM public.userapp_request "
            "WHERE tenantid = CAST(:id AS uuid) AND password IS NOT NULL"
        ),
        {"id": tenant_id},
    ).scalar()
    if waiting >= MOST_WAITING:
        raise RefusedError("Too many people are waiting. Please tell your church admin.")
    db.execute(
        text(
            """
            INSERT INTO public.userapp_request AS r
                (tenantid, username, firstname, lastname, mobile, password, emailconfirmed)
            VALUES (CAST(:tenant_id AS uuid), :email, :firstname, :lastname, :mobile, :password,
                    :confirmed)
            ON CONFLICT (tenantid, username) DO UPDATE SET
                firstname = EXCLUDED.firstname, lastname = EXCLUDED.lastname,
                mobile = EXCLUDED.mobile, password = EXCLUDED.password,
                emailconfirmed = EXCLUDED.emailconfirmed, lastupdateddate = now(),
                lastupdatedby = NULL
            WHERE EXCLUDED.emailconfirmed OR r.password IS NULL
            """
        ),
        {**new, "tenant_id": tenant_id, "password": hashed, "confirmed": is_confirmed},
    )
    db.commit()


# ==============================================================================
# New sign-ups, for admins
# ==============================================================================
def count_waiting(db: Session, tenant_id: str) -> int:
    return len(_rows(db, tenant_id))


def waiting(db: Session, tenant_id: str) -> list[dict[str, Any]]:
    """Everyone who registered and waits, the latest first, with who they may be."""
    rows = _rows(db, tenant_id)
    found = duplicates.matches_for_many(db, tenant_id, [_identity(r) for r in rows])
    return [
        {
            **{k: r[k] for k in (
                "request_id", "username", "firstname", "lastname", "mobile", "asked_on",
                "email_confirmed", "has_login", "is_member")},
            "matches": matches,
        }
        for r, matches in zip(rows, found, strict=True)
    ]


def approve(
    db: Session, tenant_id: str, church: str, by: str, request_id: int, answer: Approval
) -> tuple[dict[str, Any], Callable[[], None] | None]:
    """Create the login, or let the one they have open this church too.

    Returns the same as `logins.register`.
    """
    logins.lock_church(db, tenant_id)
    row = next((r for r in _rows(db, tenant_id) if r["request_id"] == request_id), None)
    if row is None:
        raise NotFoundError("This sign-up is no longer waiting")
    if row["is_member"]:
        raise RefusedError(
            "This email already has a login in your church. Ask them to sign in with it, or to tap Forgot "
            "Password. Then you can decline this sign-up."
        )
    new = NewLogin.model_construct(
        username=row["username"], firstname=row["firstname"], lastname=row["lastname"],
        mobile=row["mobile"], password=None, **dict(answer),
    )
    saved, _ = logins.register(db, tenant_id, church, by, new, chosen_password=row["password"])
    if saved["status"] != "created" or not email.has_mail_server():
        return saved, None
    return {**saved, "emailed": True}, lambda: _tell_approved(
        row["username"], church, row["has_login"])


def _tell_approved(address: str, church: str, had_login: bool) -> None:
    try:
        email.send_approved_email(address, church, had_login)
    except (OSError, ValueError):
        logger.exception("Could not send the approval email. Check the SMTP settings")


def _identity(row: dict[str, Any]) -> Identity:
    return Identity(
        f"{row['firstname']} {row['lastname']}", (row["mobile"],) if row["mobile"] else (),
        (row["username"],), is_under_18=False,
    )


def _rows(db: Session, tenant_id: str) -> list[dict[str, Any]]:
    return [dict(r) for r in db.execute(
        text(
            """
            SELECT r.requestid AS request_id, r.username, r.firstname, r.lastname, r.mobile,
                   r.password, r.emailconfirmed AS email_confirmed,
                   COALESCE(r.lastupdateddate, r.createddate) AS asked_on,
                   EXISTS (SELECT 1 FROM public.userapp u WHERE lower(u.username) = r.username)
                       AS has_login,
                   EXISTS (SELECT 1 FROM public.userapp u
                           JOIN public.user_tenants ut ON ut.userid = u.userid
                           WHERE lower(u.username) = r.username AND ut.tenantid = r.tenantid)
                       AS is_member
            FROM public.userapp_request r
            WHERE r.tenantid = CAST(:tenant_id AS uuid) AND r.password IS NOT NULL
            ORDER BY asked_on DESC, r.requestid DESC
            """
        ),
        {"tenant_id": tenant_id},
    ).mappings()]
