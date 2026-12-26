"""New logins. Each one belongs to a person record from the start.

`register` first looks for the same person in the church (see
`app/services/duplicates.py`), and leaves the decision to the admin. `invite`
starts from a person record, so it needs no such check.

The login, its person and the link to choose a password are saved together. The
caller sends the email with the returned function, after the response.
"""

import secrets
from collections.abc import Callable
from typing import Any

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.auth import RegisterRequest
from app.schemas.duplicates import Invite, NewLogin
from app.services import directory, duplicates
from app.services.auth_service import AuthService
from app.services.email import invites_by_email
from app.services.errors import RefusedError
from app.services.matching import FAMILY, Identity
from app.services.password_reset import invite as invitation

SendEmail = Callable[[], None]


def lock_church(db: Session, tenant_id: str) -> None:
    """Two admins, or two quick taps, must not make the same person twice."""
    db.execute(
        text("SELECT 1 FROM public.tenant WHERE tenantid = CAST(:id AS uuid) FOR UPDATE"),
        {"id": tenant_id},
    )


def register(
    db: Session, tenant_id: str, church: str, by: str, new: NewLogin,
    chosen_password: str | None = None,
) -> tuple[dict[str, Any], SendEmail | None]:
    """Create a login, or say who may be the same person.

    The `status` of the answer is "created", "match" with the `matches` to decide
    about, or "waiting" after the admin chose to decide later.

    `chosen_password` is the hash of the password of someone who registered themselves
    (see `app/services/signups.py`). They said that they are 18 or over. If they have a
    login at another church, that login and its own password open this church too.
    """
    lock_church(db, tenant_id)
    if not chosen_password:
        _refuse_existing(db, new.username)
        _refuse_without_password(new.username, new.password)
    typed = f"{new.firstname} {new.lastname}"
    matches = duplicates.matches_for_new(
        db, tenant_id,
        Identity(typed, (new.mobile,) if new.mobile else (), (new.username,),
                 is_under_18=False if chosen_password else None),
    )
    if new.decision == "later":
        _put_on_hold(db, tenant_id, by, new)
        db.commit()
        return {"status": "waiting"}, None

    if new.decision == "same":
        known = next((m for m in matches if m["party_id"] and m["party_id"] == new.same_as), None)
        if known is None:
            raise RefusedError("This person has just been changed. Please check again.")
        user = _login_for(db, tenant_id, by, new, chosen_password)
        user_id, party_id = str(user.userid), known["party_id"]
        duplicates.connect_login(db, tenant_id, party_id, user_id, new.mobile, by)
        name = typed if new.use_new_name else known["name"]
        _use_name(db, tenant_id, party_id, user_id, name, by)
        # Whoever else looked similar is still in the list of possible duplicates.
    else:
        seen = {(p.party_id, p.user_id and str(p.user_id)) for p in new.different_from}
        unseen = [m for m in matches if (m["party_id"], m["user_id"]) not in seen]
        if unseen and (new.decision is None or any(m["strength"] != FAMILY for m in unseen)):
            return {"status": "match", "matches": matches}, None
        user = _login_for(db, tenant_id, by, new, chosen_password)
        party_id = _new_person(
            db, tenant_id, str(user.userid), new.mobile, matches, by,
            entered_by=str(user.userid) if chosen_password else by,
        )
        if chosen_password and party_id:
            # A login from another church may have another spelling, which stays there.
            _use_name(db, tenant_id, party_id, str(user.userid), typed, by)
            directory._set_under_18(db, party_id, False, by=by)
            duplicates.ask_new_member_to_confirm(db, party_id, by)

    db.execute(
        text(
            "DELETE FROM public.userapp_request "
            "WHERE tenantid = CAST(:tenant_id AS uuid) AND username = :username"
        ),
        {"tenant_id": tenant_id, "username": new.username},
    )
    send_email = (
        None if new.password or chosen_password else invitation(db, user, church)
    )
    answer = {
        "status": "created", "party_id": party_id, "emailed": send_email is not None,
        "user": {"userid": str(user.userid), "username": user.username},
    }
    db.commit()
    return answer, send_email


def invite(
    db: Session, tenant_id: str, church: str, by: str, party_id: int, new: Invite
) -> tuple[dict[str, Any], SendEmail | None]:
    """Create a login for someone who has a person record already."""
    username = str(new.email).lower()
    person = directory._person(db, tenant_id, party_id, lock=True)
    _refuse_existing(db, username)
    _refuse_without_password(username, new.password)
    if person["has_left"]:
        raise RefusedError("This person was removed from your church.")
    if person["waiting"]:
        raise RefusedError("This person is waiting for approval. Please decide that first.")
    first, _, last = (person["partyname"] or "").strip().rpartition(" ")
    user = _create(db, tenant_id, by, username, new.password, first or last, last if first else "")
    duplicates.connect_login(db, tenant_id, party_id, str(user.userid), None, by)
    if not person["isunder18"] and directory._details(db, party_id)["email"] is None:
        directory.save_contact(db, party_id, "Email", None, username, by)
    send_email = None if new.password else invitation(db, user, church)
    db.commit()
    saved = duplicates.record(db, tenant_id, party_id)
    return {**saved, "emailed": send_email is not None}, send_email


def _refuse_existing(db: Session, username: str) -> None:
    if AuthService(db).repo.get_by_username(username):
        raise ValueError("Username already exists")


def _refuse_without_password(username: str, password: str | None) -> None:
    """A password can be left out only if a link can reach the member."""
    if password:
        return
    if not invites_by_email():
        raise RefusedError("Please enter a password for the member.")
    try:
        TypeAdapter(EmailStr).validate_python(username)
    except ValidationError as exc:
        raise RefusedError(
            "Please enter an email address, because the member gets a link to choose a password."
        ) from exc


def _login_for(db: Session, tenant_id: str, by: str, new: NewLogin, chosen_password: str | None):
    """A new login, or the one that somebody who registered has from another church."""
    repo = AuthService(db).repo
    known = repo.get_by_username(new.username) if chosen_password else None
    if known is None:
        user = _create(db, tenant_id, by, new.username, new.password, new.firstname, new.lastname)
        if chosen_password:
            user.password = chosen_password
            db.flush()
        return user
    if not known.is_active:
        raise RefusedError(
            "This person's login is deactivated at another church. That church has to "
            "reactivate it first."
        )
    # The password they typed when they registered is not used. Anyone can type one.
    repo.add_to_church(known, tenant_id, by)
    return known


def _create(
    db: Session, tenant_id: str, by: str, username: str, password: str | None, first: str, last: str
):
    # model_construct, because a person record may have only one name.
    request = RegisterRequest.model_construct(
        username=username, firstname=first, lastname=last,
        # Nobody knows this one. The member replaces it with the link in the email.
        password=password or secrets.token_urlsafe(32),
    )
    return AuthService(db).register(request, tenant_id=tenant_id, created_by=by, commit=False)


def _new_person(
    db: Session, tenant_id: str, user_id: str, mobile: str | None, matches: list[dict], by: str,
    entered_by: str,
) -> int | None:
    """Give a new login its own record, and remember who it is not.

    None if there is no Member role, which a record needs. The login works anyway.
    """
    if directory._user(db, tenant_id, user_id)["role_id"] is None:
        return None
    party_id = directory._party_for_user(db, tenant_id, user_id, by=entered_by)
    directory.save_contact(db, party_id, "Mobile", None, mobile, entered_by)
    duplicates.keep_apart(db, by, party_id, [
        m["party_id"] or directory._party_for_user(db, tenant_id, m["user_id"], by=by)
        for m in matches if m["strength"] != FAMILY
    ])
    return party_id


def _use_name(
    db: Session, tenant_id: str, party_id: int, user_id: str, name: str, by: str
) -> None:
    """Give the login and the person the same spelling of their name."""
    if directory._person(db, tenant_id, party_id)["partyname"] != name:
        db.execute(
            text(
                "UPDATE public.party SET partyname = :name, lastupdateddate = now(), "
                "lastupdatedby = CAST(:by AS uuid) WHERE partyid = :id"
            ),
            {"name": name, "by": by, "id": party_id},
        )
    duplicates.rename_login(db, tenant_id, user_id, name, by)


def _put_on_hold(db: Session, tenant_id: str, by: str, new: NewLogin) -> None:
    db.execute(
        text(
            """
            INSERT INTO public.userapp_request
                (tenantid, username, firstname, lastname, mobile, createdby)
            VALUES (CAST(:tenant_id AS uuid), :username, :first, :last, :mobile, CAST(:by AS uuid))
            ON CONFLICT (tenantid, username) DO UPDATE SET
                firstname = EXCLUDED.firstname, lastname = EXCLUDED.lastname,
                mobile = EXCLUDED.mobile, lastupdateddate = now(),
                lastupdatedby = EXCLUDED.createdby
            """
        ),
        {
            "tenant_id": tenant_id, "username": new.username, "first": new.firstname,
            "last": new.lastname, "mobile": new.mobile, "by": by,
        },
    )
