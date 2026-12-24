import argparse
import logging
from threading import Lock
from urllib.parse import parse_qs, urlsplit

import flet as ft
import httpx

from church_screens import ChurchScreens
from directory_screens import DirectoryScreens, heading
from member_screens import AMBER, BLUE, INK, MUTED, NAVY, MemberScreens, summary
from rota_screens import PersonPicker, RotaScreens, services_summary
from serving_screens import ServingScreens, checks_summary, serving_summary

# On Windows desktop / local preview use http://127.0.0.1:8000
# On a real phone on the same Wi-Fi, use http://<YOUR-PC-IP>:8000
API_BASE = "http://127.0.0.1:8000"

LOGIN_PATH = "/login"
REGISTER_PATH = "/register"
FORGOT_PASSWORD_PATH = "/forgot-password"
RESET_PASSWORD_PATH = "/reset-password"
ME_PATH = "/me"  # Optional fallback if /login doesn't return role/is_admin


def extract_is_admin(data: dict) -> bool:
    """Best-effort check for admin privileges from a login/profile payload."""
    if not isinstance(data, dict):
        return False

    if data.get("is_admin") is True:
        return True

    role = str(data.get("role") or "").strip().lower()
    if role == "admin":
        return True

    roles = data.get("roles")
    if isinstance(roles, (list, tuple, set)):
        return any(str(r).strip().lower() == "admin" for r in roles)

    user_obj = data.get("user")
    if isinstance(user_obj, dict):
        return extract_is_admin(user_obj)

    return False


def home_labels(data: dict, username: str, is_admin: bool) -> dict:
    """Build the home screen text from the /login response.

    Falls back to general wording when the account has no church, name or role.
    """
    user = data.get("user") or {}
    names = [(user.get(key) or "").strip() for key in ("firstname", "lastname")]
    full_name = " ".join(name for name in names if name)
    church = (data.get("tenant_name") or "").strip()
    role = (data.get("role_name") or "").strip() or ("Admin" if is_admin else "Member")
    return {
        "welcome": f"Welcome to {church}" if church else "Welcome to FaithConnect",
        "person": f"{full_name or username}, {role}",
    }


def error_message(resp: httpx.Response) -> str:
    """Return the backend's explanation of a refused request, in plain words."""
    try:
        detail = resp.json()["detail"]
    except (ValueError, KeyError, TypeError):
        detail = None
    if isinstance(detail, str):
        return detail
    if resp.status_code == 422:
        return "Please check what you entered and try again."
    return f"Something went wrong ({resp.status_code}). Please try again."


def reset_token_from_route(route: str | None) -> str | None:
    """Return the token when the app was opened from a password-reset email link."""
    parts = urlsplit(route or "")
    if parts.path.rstrip("/") != RESET_PASSWORD_PATH:
        return None
    return parse_qs(parts.query).get("token", [""])[0]


def main(page: ft.Page):
    page.title = "FaithConnect"
    page.theme_mode = ft.ThemeMode.LIGHT

    # Mobile-friendly width when previewing on Windows
    page.window.width = 400
    page.window.height = 780

    # Simple in-memory session state
    session = {
        "token": None,
        "username": None,
        "role": "member",
        "is_admin": False,
        "labels": {"welcome": "", "person": ""},
    }

    def api_client() -> httpx.Client:
        """Return a connection to the backend.

        It passes on the visitor's address, because all calls come from this app
        when it runs in the browser. The backend limits attempts per address.
        """
        address = page.client_ip
        return httpx.Client(timeout=30.0, headers={"X-Forwarded-For": address} if address else {})

    busy = Lock()

    def in_background(handler):
        """Make an event handler that runs `handler` on its own thread.

        Use it for everything that calls the backend. All visitors share one
        thread for events in the browser version, so a handler that waits there
        would freeze the app for everyone. Taps are ignored while one is running.
        """
        def work(*args):
            try:
                handler(*args)
            except Exception:
                logging.getLogger("faithconnect").exception("A screen action failed")
                spinner.visible = False
                set_status("Something went wrong. Please try again.", ft.Colors.RED_700)
            finally:
                busy.release()

        def start(*args):
            if busy.acquire(blocking=False):
                page.run_thread(work, *args)

        return start

    status_text = ft.Text("", selectable=True)
    spinner = ft.ProgressRing(visible=False)

    # --- Login Controls ---
    login_username = ft.TextField(label="Username (Email Address)", autofocus=True)
    login_password = ft.TextField(
        label="Password",
        password=True,
        can_reveal_password=True,
    )

    # --- Admin Register Controls ---
    reg_username = ft.TextField(label="Member Username (Email Address)")
    reg_password = ft.TextField(
        label="Temporary Password",
        password=True,
        can_reveal_password=True,
    )
    reg_password_confirm = ft.TextField(
        label="Confirm Temporary Password",
        password=True,
        can_reveal_password=True,
    )
    reg_firstname = ft.TextField(label="First name")
    reg_lastname = ft.TextField(label="Last name")

    # --- Forgot Password Controls ---
    forgot_email = ft.TextField(
        label="Username (Email address)",
        keyboard_type=ft.KeyboardType.EMAIL,
    )

    # --- Reset Password Controls ---
    reset_password_new = ft.TextField(
        label="New password",
        password=True,
        can_reveal_password=True,
        helper="At least 8 characters",
    )
    reset_password_confirm = ft.TextField(
        label="Confirm new password",
        password=True,
        can_reveal_password=True,
    )

    # --- Welcome / Home Controls ---
    welcome_church_text = ft.Text("", size=26, weight=ft.FontWeight.BOLD, color=INK)
    welcome_user_text = ft.Text("", size=16, color=MUTED)
    members_summary = ft.Text("", size=14, color=MUTED)
    requests_summary = ft.Text("", size=14, color=MUTED)
    rota_summary = ft.Text("", size=14, color=MUTED)
    roles_summary = ft.Text("", size=14, color=MUTED)
    safeguarding_summary = ft.Text("", size=14, color=MUTED)

    # The family an admin is changing, and the screen they came from.
    managed = {"user_id": None, "on_back": None}

    def set_status(message: str, color=ft.Colors.BLUE_GREY_700):
        status_text.value = message
        status_text.color = color
        page.update()

    def validate_password_match(_e=None):
        p1 = reg_password.value or ""
        p2 = reg_password_confirm.value or ""

        if p2 and p1 != p2:
            reg_password_confirm.error = "Passwords do not match"
        else:
            reg_password_confirm.error = None

        page.update()

    reg_password.on_change = validate_password_match
    reg_password_confirm.on_change = validate_password_match

    def show_screen(view, title=None, on_back=None, action=None, scroll=True):
        """Show one screen and hide the others.

        `title` adds the blue bar, `on_back` its back arrow and `action` a
        floating button. Use `scroll=False` for a screen that scrolls by itself.
        """
        for screen in (auth_section, reset_view, home_view, admin_register_view,
                       members.list_view, members.details_view, *directory.views,
                       picker.view, *rota.views, *church.views, *serving.views):
            screen.visible = screen is view
        app_name.visible = title is None
        page.appbar = ft.AppBar(
            title=ft.Text(title, size=20, weight=ft.FontWeight.W_500),
            leading=ft.IconButton(
                ft.Icons.ARROW_BACK,
                icon_color=ft.Colors.WHITE,
                tooltip="Back",
                on_click=in_background(on_back),
            ) if on_back else None,
            automatically_imply_leading=False,
            center_title=False,
            bgcolor=NAVY,
            color=ft.Colors.WHITE,
        ) if title else None
        page.floating_action_button = action
        page.scroll = ft.ScrollMode.AUTO if scroll else None
        page.padding = ft.Padding.all(24 if scroll else 0)
        status_box.padding = ft.Padding.symmetric(horizontal=0 if scroll else 16)
        content.expand = not scroll
        set_status("")

    def show_login(_e=None):
        login_view.visible = True
        forgot_view.visible = False
        show_screen(auth_section)

    def show_forgot_password(_e=None):
        login_view.visible = False
        forgot_view.visible = True
        if login_username.value and login_username.value.strip():
            forgot_email.value = login_username.value.strip()
        show_screen(auth_section)

    def show_reset_password():
        reset_password_new.value = reset_password_confirm.value = ""
        show_screen(reset_view)

    def show_home(_e=None):
        welcome_church_text.value = session["labels"]["welcome"]
        welcome_user_text.value = session["labels"]["person"]
        for item in admin_items:
            item.visible = session["is_admin"]
        members_summary.value = "See who is registered"
        requests_summary.value = "Approve changes members ask for"
        rota_summary.value = "Plan who does what"
        roles_summary.value = "Record who serves as what"
        safeguarding_summary.value = "Keep DBS and training up to date"
        rota_summary.color = safeguarding_summary.color = MUTED
        show_screen(home_view, "FaithConnect")
        if session["is_admin"] and members.load():
            members_summary.value = summary(members.members)
            if directory.load_requests():
                requests_summary.value = directory.requests_summary()
            found = call_api("GET", "/admin/home")
            if found:
                rota_summary.value = services_summary(found["coming"])
                rota_summary.color = (
                    AMBER if any(s["to_fill"] for s in found["coming"]) else MUTED
                )
                roles_summary.value = serving_summary(found["serving"])
                safeguarding_summary.value = checks_summary(found["checks"])
                safeguarding_summary.color = AMBER if found["checks"] else MUTED
            page.update()

    def show_members(_e=None):
        show_screen(
            members.list_view,
            "Members",
            on_back=show_home,
            action=ft.FloatingActionButton(
                content="Register member",
                icon=ft.Icons.ADD,
                bgcolor=BLUE,
                foreground_color=ft.Colors.WHITE,
                shape=ft.StadiumBorder(),
                on_click=lambda _e: show_admin_register(on_back=show_members),
            ),
            scroll=False,
        )
        if members.load():
            page.update()

    def show_member_details():
        show_screen(members.details_view, "Member details", on_back=show_members)

    def show_directory(_e=None):
        directory.is_admin = session["is_admin"]
        show_screen(directory.search_view, "Church directory", on_back=show_home, scroll=False)
        if directory.load():
            page.update()

    def show_family():
        show_screen(directory.family_view, directory.family_title, on_back=show_directory)

    def show_my_listing(_e=None):
        if directory.load_listing():
            show_screen(directory.listing_view, "My directory listing", on_back=show_home)

    def show_admin_family(_e=None):
        if directory.load_admin_family(managed["user_id"]):
            show_screen(directory.admin_family_view, "Family", on_back=managed["on_back"])

    def show_member_family(_e=None):
        managed.update(
            user_id=members.current and members.current["userid"],
            on_back=lambda _e: show_member_details(),
        )
        show_admin_family()

    def show_family_from_directory(user_id: str):
        managed.update(user_id=user_id, on_back=show_directory)
        show_admin_family()

    def show_my_family(_e=None):
        if directory.load_my_family():
            show_screen(directory.my_family_view, "My family", on_back=show_home)

    def show_requests(_e=None):
        if directory.load_requests():
            show_screen(directory.requests_view, "Family requests", on_back=show_home)

    def show_family_form(title: str):
        show_screen(directory.form_view, title, on_back=close_family_form)

    def close_family_form(_e=None):
        {
            "admin_family": show_admin_family,
            "my_family": show_my_family,
            "requests": show_requests,
        }[directory.form_parent]()

    def show_admin_register(_e=None, on_back=None):
        if not session["is_admin"]:
            show_home()
            set_status("Access denied: Only admins can register new users.", ft.Colors.RED_700)
            return
        show_screen(admin_register_view, "Register member", on_back=on_back or show_home)

    def call_api(method: str, path: str, json=None, done: str = ""):
        """Send a signed-in request. Returns the JSON, or None after showing the error."""
        spinner.visible = True
        page.update()
        try:
            with api_client() as client:
                resp = client.request(
                    method,
                    f"{API_BASE}{path}",
                    json=json,
                    headers={"Authorization": f"Bearer {session['token']}"},
                )
        except httpx.HTTPError as exc:
            spinner.visible = False
            set_status(f"Connection error: {exc}", ft.Colors.RED_700)
            return None
        spinner.visible = False
        if resp.is_success:
            set_status(done, ft.Colors.GREEN_700)
            return resp.json()
        if resp.status_code == 401:
            handle_logout(None)
            set_status("Please sign in again.", ft.Colors.RED_700)
            return None
        set_status(error_message(resp), ft.Colors.RED_700)
        return None

    members = MemberScreens(
        page, call_api, in_background,
        on_open_member=show_member_details, on_open_family=show_member_family,
    )
    directory = DirectoryScreens(
        page, call_api, in_background,
        on_open_family=show_family, on_open_form=show_family_form,
        on_form_closed=close_family_form, on_manage_family=show_family_from_directory,
    )
    picker = PersonPicker(page, call_api, in_background, show_screen)
    rota = RotaScreens(page, call_api, in_background, show_screen, show_home, picker)
    church = ChurchScreens(page, call_api, in_background, show_screen, show_home)
    serving = ServingScreens(page, call_api, in_background, show_screen, show_home, picker)

    def handle_logout(_e):
        session["token"] = None
        session["username"] = None
        session["role"] = "member"
        session["is_admin"] = False
        session["labels"] = {"welcome": "", "person": ""}
        members.clear()
        for screens in (directory, picker, rota, church, serving):
            screens.clear()
        login_password.value = ""
        reg_username.value = ""
        reg_password.value = ""
        reg_password_confirm.value = ""
        reg_password_confirm.error = None
        reg_firstname.value = ""
        reg_lastname.value = ""
        show_login()

    def fetch_current_user_admin_status(client: httpx.Client, token: str) -> bool:
        """Fallback to /me if /login response didn't explicitly include role info."""
        if not token:
            return False
        try:
            me_resp = client.get(
                f"{API_BASE}{ME_PATH}",
                headers={"Authorization": f"Bearer {token}"},
            )
            if me_resp.is_success and "application/json" in me_resp.headers.get("content-type", ""):
                return extract_is_admin(me_resp.json())
        except httpx.HTTPError:
            pass
        return False

    def start_session(data: dict, client: httpx.Client):
        """Open the home screen from the response of /login or /reset-password."""
        token = data.get("access_token") or data.get("token")
        is_admin = extract_is_admin(data)
        if not is_admin and token:
            is_admin = fetch_current_user_admin_status(client, token)

        session["token"] = token
        session["username"] = (data.get("user") or {}).get("username") or ""
        session["is_admin"] = is_admin
        session["role"] = "admin" if is_admin else "member"
        session["labels"] = home_labels(data, session["username"], is_admin)
        show_home()

    def handle_login(_e):
        if not login_username.value.strip() or not login_password.value:
            set_status("Username and password are required.", ft.Colors.RED_700)
            return

        spinner.visible = True
        set_status("Signing in...")

        payload = {
            "username": login_username.value.strip(),
            "password": login_password.value,
        }

        try:
            with api_client() as client:
                resp = client.post(f"{API_BASE}{LOGIN_PATH}", json=payload)

                if resp.is_success:
                    login_password.value = ""
                    start_session(resp.json(), client)
                else:
                    set_status(error_message(resp), ft.Colors.RED_700)
        except httpx.HTTPError as exc:
            set_status(f"Connection error: {exc}", ft.Colors.RED_700)
        finally:
            spinner.visible = False
            page.update()

    def handle_register(_e):
        if not session["is_admin"]:
            set_status("Only admins can create member accounts.", ft.Colors.RED_700)
            return

        username = (reg_username.value or "").strip()
        password = reg_password.value or ""
        password_confirm = reg_password_confirm.value or ""

        reg_username.error = None
        reg_password.error = None
        reg_password_confirm.error = None

        if not username:
            reg_username.error = "Username is required"
            set_status("Username and both password fields are required.", ft.Colors.RED_700)
            page.update()
            return

        if not password or not password_confirm:
            if not password:
                reg_password.error = "Temporary password is required"
            if not password_confirm:
                reg_password_confirm.error = "Please confirm the password"
            set_status("Username and both password fields are required.", ft.Colors.RED_700)
            page.update()
            return

        if not (reg_firstname.value or "").strip() or not (reg_lastname.value or "").strip():
            set_status("First name and last name are required.", ft.Colors.RED_700)
            return

        if password != password_confirm:
            reg_password_confirm.error = "Passwords do not match"
            set_status("Passwords do not match. Please re-enter both entries.", ft.Colors.RED_700)
            page.update()
            return

        if len(password) < 8:
            reg_password.error = "Must be at least 8 characters"
            set_status("Password must be at least 8 characters long.", ft.Colors.RED_700)
            page.update()
            return

        spinner.visible = True
        set_status("Creating member account...")

        payload = {
            "username": username,
            "password": password,
            "firstname": reg_firstname.value.strip(),
            "lastname": reg_lastname.value.strip(),
        }

        headers = {}
        if session["token"]:
            headers["Authorization"] = f"Bearer {session['token']}"

        try:
            with api_client() as client:
                resp = client.post(
                    f"{API_BASE}{REGISTER_PATH}",
                    json=payload,
                    headers=headers,
                )

            if resp.is_success:
                church = resp.json().get("tenant_name")
                account = f"{username} at {church}" if church else username
                set_status(
                    f"Account created for {account}. Share the credentials securely with the member.",
                    ft.Colors.GREEN_700,
                )
                reg_username.value = ""
                reg_password.value = ""
                reg_password_confirm.value = ""
                reg_password_confirm.error = None
                reg_firstname.value = ""
                reg_lastname.value = ""
            else:
                set_status(error_message(resp), ft.Colors.RED_700)
        except httpx.HTTPError as exc:
            set_status(f"Connection error: {exc}", ft.Colors.RED_700)
        finally:
            spinner.visible = False
            page.update()

    def handle_forgot_password(_e):
        email = (forgot_email.value or "").strip()
        if not email:
            set_status("Please enter your email address.", ft.Colors.RED_700)
            return

        spinner.visible = True
        set_status("Sending reset link...")

        try:
            with api_client() as client:
                resp = client.post(
                    f"{API_BASE}{FORGOT_PASSWORD_PATH}",
                    json={"username": email},
                )

            if resp.is_success:
                set_status(
                    "If an account exists for that email, a password reset link has been sent.",
                    ft.Colors.GREEN_700,
                )
            else:
                set_status(error_message(resp), ft.Colors.RED_700)
        except httpx.HTTPError as exc:
            set_status(f"Connection error: {exc}", ft.Colors.RED_700)
        finally:
            spinner.visible = False
            page.update()

    def handle_reset_password(_e):
        password = reset_password_new.value or ""
        reset_password_new.error = (
            None if len(password) >= 8 else "Must be at least 8 characters"
        )
        reset_password_confirm.error = (
            None if password == reset_password_confirm.value else "Passwords do not match"
        )
        if reset_password_new.error or reset_password_confirm.error:
            set_status("")
            return

        spinner.visible = True
        set_status("Saving your new password...")
        try:
            with api_client() as client:
                resp = client.post(
                    f"{API_BASE}{RESET_PASSWORD_PATH}",
                    json={"token": reset_token_from_route(page.route), "new_password": password},
                )
                if resp.is_success:
                    reset_password_new.value = reset_password_confirm.value = ""
                    start_session(resp.json(), client)
                    # Take the used link out of the address bar.
                    page.run_task(page.push_route, "/")
                elif resp.status_code in (400, 422):
                    set_status(
                        "This reset link is not valid or has expired. Please ask for a new one.",
                        ft.Colors.RED_700,
                    )
                else:
                    set_status(error_message(resp), ft.Colors.RED_700)
        except httpx.HTTPError as exc:
            set_status(f"Connection error: {exc}", ft.Colors.RED_700)
        finally:
            spinner.visible = False
            page.update()

    # --- Views ---
    login_view = ft.Column(
        controls=[
            ft.Text("Sign in", size=20, weight=ft.FontWeight.W_600),
            ft.Text(
                "Accounts are created by church admins and shared with members.",
                size=13,
                color=ft.Colors.GREY_700,
            ),
            login_username,
            login_password,
            ft.Container(
                content=ft.Button(
                    content=ft.Text("Login"),
                    icon=ft.Icons.LOGIN,
                    on_click=in_background(handle_login),
                ),
                width=350,
            ),
            ft.TextButton("Forgot Password", on_click=show_forgot_password),
        ],
        spacing=12,
        visible=True,
    )

    forgot_view = ft.Column(
        controls=[
            ft.Text("Forgot Password", size=20, weight=ft.FontWeight.W_600),
            ft.Text(
                "Enter your email address and a link to reset your password will be sent to that username.",
                size=13,
                color=ft.Colors.GREY_700,
            ),
            forgot_email,
            ft.Container(
                content=ft.Button(
                    content=ft.Text("Send Reset Link"),
                    icon=ft.Icons.LOCK_RESET,
                    on_click=in_background(handle_forgot_password),
                ),
                width=350,
            ),
            ft.TextButton("Back to Login", on_click=show_login),
        ],
        spacing=12,
        visible=False,
    )

    auth_section = ft.Column(
        controls=[
            ft.Divider(),
            login_view,
            forgot_view,
        ],
        spacing=14,
        visible=True,
    )

    reset_view = ft.Column(
        controls=[
            ft.Divider(),
            ft.Text("Choose a new password", size=20, weight=ft.FontWeight.W_600),
            ft.Text(
                "Enter your new password twice. You will then be signed in.",
                size=15,
                color=MUTED,
            ),
            reset_password_new,
            reset_password_confirm,
            ft.FilledButton(
                "Save and sign in",
                height=50,
                bgcolor=BLUE,
                color=ft.Colors.WHITE,
                on_click=in_background(handle_reset_password),
            ),
            ft.TextButton("Ask for a new link", on_click=show_forgot_password),
        ],
        horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        spacing=18,
        visible=False,
    )

    def home_card(icon, title: str, subtitle: ft.Text, on_click) -> ft.Container:
        return ft.Container(
            content=ft.Row(
                [
                    ft.Icon(icon, size=28, color=BLUE),
                    ft.Column(
                        [ft.Text(title, size=17, weight=ft.FontWeight.W_500, color=INK), subtitle],
                        spacing=2,
                        expand=True,
                    ),
                    ft.Icon(ft.Icons.CHEVRON_RIGHT, size=20, color=MUTED),
                ],
                spacing=16,
            ),
            padding=ft.Padding.symmetric(horizontal=16, vertical=15),
            border=ft.Border.all(1, "#B9C5D8"),
            border_radius=12,
            ink=True,
            on_click=on_click,
        )

    members_card = home_card(
        ft.Icons.PEOPLE_OUTLINE, "Members", members_summary, in_background(show_members)
    )
    requests_card = home_card(
        ft.Icons.HOW_TO_REG, "Family requests", requests_summary, in_background(show_requests)
    )
    admin_register_card = home_card(
        ft.Icons.PERSON_ADD_ALT,
        "Register member",
        ft.Text("Create a sign-in for someone new", size=14, color=MUTED),
        show_admin_register,
    )
    # Only admins see these, from the heading down.
    admin_items = [
        ft.Container(heading("For admins"), padding=ft.Padding.only(top=8)),
        members_card,
        requests_card,
        home_card(
            ft.Icons.CALENDAR_TODAY, "Services and rota", rota_summary,
            in_background(rota.show_services),
        ),
        home_card(
            ft.Icons.PERSON_OUTLINE, "Roles", roles_summary, in_background(serving.show_roles)
        ),
        home_card(
            ft.Icons.VERIFIED_USER_OUTLINED, "Safeguarding checks", safeguarding_summary,
            in_background(serving.show_checks),
        ),
        home_card(
            ft.Icons.CHURCH_OUTLINED,
            "Church details",
            ft.Text("Contacts, address and beliefs", size=14, color=MUTED),
            in_background(church.show_details),
        ),
        admin_register_card,
    ]

    home_view = ft.Column(
        controls=[
            ft.Row([ft.Icon(ft.Icons.CHURCH, size=52, color=BLUE)]),
            welcome_church_text,
            welcome_user_text,
            ft.Container(height=8),
            home_card(
                ft.Icons.IMPORT_CONTACTS,
                "Church directory",
                ft.Text("Find a member or family", size=14, color=MUTED),
                in_background(show_directory),
            ),
            home_card(
                ft.Icons.LOCK_OUTLINE,
                "My directory listing",
                ft.Text("Choose what others can see", size=14, color=MUTED),
                in_background(show_my_listing),
            ),
            home_card(
                ft.Icons.FAMILY_RESTROOM,
                "My family",
                ft.Text("Add your husband, wife or children", size=14, color=MUTED),
                in_background(show_my_family),
            ),
            home_card(
                ft.Icons.CALENDAR_TODAY,
                "My rota",
                ft.Text("See when you are serving", size=14, color=MUTED),
                in_background(rota.show_my_rota),
            ),
            *admin_items,
            ft.Container(height=8),
            ft.OutlinedButton("Log out", icon=ft.Icons.LOGOUT, height=48, on_click=in_background(handle_logout)),
        ],
        horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        spacing=12,
        visible=False,
    )

    admin_register_view = ft.Column(
        controls=[
            ft.Text(
                "Create a username and temporary password to share with the member.",
                size=15,
                color=MUTED,
            ),
            reg_username,
            reg_password,
            reg_password_confirm,
            reg_firstname,
            reg_lastname,
            ft.FilledButton(
                "Create member account",
                height=50,
                bgcolor=BLUE,
                color=ft.Colors.WHITE,
                on_click=in_background(handle_register),
            ),
        ],
        horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        spacing=18,
        visible=False,
    )

    app_name = ft.Text("FaithConnect", size=28, weight=ft.FontWeight.BOLD)
    status_box = ft.Container(content=ft.Column([spinner, status_text], tight=True))
    content = ft.Column(
        controls=[
            app_name,
            auth_section,
            reset_view,
            home_view,
            members.list_view,
            members.details_view,
            *directory.views,
            picker.view,
            *rota.views,
            *church.views,
            *serving.views,
            admin_register_view,
            status_box,
        ],
        spacing=14,
    )
    page.add(content)
    if reset_token_from_route(page.route) is None:
        show_login()
    else:
        show_reset_password()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the FaithConnect app.")
    parser.add_argument(
        "--web",
        action="store_true",
        help="open in the browser, which password-reset links need",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="with --web: use 0.0.0.0 to open the app from a phone on the same Wi-Fi",
    )
    parser.add_argument("--port", type=int, default=8550, help="with --web")
    args = parser.parse_args()
    if args.web:
        ft.run(main, view=ft.AppView.WEB_BROWSER, host=args.host, port=args.port)
    else:
        ft.run(main)
