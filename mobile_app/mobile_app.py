import argparse
import logging
from datetime import date
from threading import Lock
from urllib.parse import parse_qs, urlsplit

import flet as ft
import httpx

from church_choice import ChurchChoice
from church_screens import ChurchScreens
from directory_screens import DirectoryScreens
from duplicate_screens import DuplicateScreens
from home_screen import HomeScreen
from join_screens import JoinScreens, code_from_route
from member_rota import MemberRota
from member_screens import BLUE, INK, MUTED, NAVY, MemberScreens
from menu import BAR, BAR_THEME, Menu
from my_rota import state_of
from rota_screens import PersonPicker, RotaScreens
from service_parts import WIDE
from serving_screens import ServingScreens
from signup_screens import SignupScreens

# On Windows desktop / local preview use http://127.0.0.1:8000
# On a real phone on the same Wi-Fi, use http://<YOUR-PC-IP>:8000
API_BASE = "http://127.0.0.1:8000"

LOGIN_PATH = "/login"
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
    page.theme = ft.Theme(navigation_bar_theme=BAR_THEME)

    # Mobile-friendly width when previewing on Windows
    page.window.width = 400
    page.window.height = 780

    # Simple in-memory session state
    session = {
        "token": None,
        "username": None,
        "role": "member",
        "is_admin": False,
    }
    # The open screen's title, back, action and scroll, to draw it again in another size.
    shown: dict = {}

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

    # The family an admin is changing, and the screen they came from.
    managed = {"user_id": None, "on_back": None}

    def set_status(message: str, color=ft.Colors.BLUE_GREY_700):
        status_text.value = message
        status_text.color = color
        page.update()

    def show_screen(view, title=None, on_back=None, action=None, scroll=True, bare=False):
        """Show one screen and hide the others.

        `title` adds the menu and the heading, `on_back` a back arrow and `action`
        a floating button. Use `scroll=False` for a screen that scrolls by itself,
        and `bare` for one that fills the window, without the app's name and margins.
        """
        for screen in content.controls:
            screen.visible = screen is view or screen is status_box
        app_name.visible = title is None and not bare
        shown.update(title=title, on_back=on_back, action=action, scroll=scroll, bare=bare)
        dress()
        set_status("")

    def dress():
        """Put the menu, the heading and the margins around the open screen."""
        title, on_back, action = shown["title"], shown["on_back"], shown["action"]
        is_wide = (page.width or 0) >= WIDE
        # A screen that goes back to the home screen may be one that the menu opens.
        item = menu.at_title(title) if title and on_back in (None, show_home) else None
        if item:
            menu.at = item
            on_back = None if is_wide or item in BAR else show_more
        if title:
            count_waiting(item)
            menu.draw()
        menu.side.visible = bool(title) and is_wide
        page.navigation_bar = menu.bar if title and not is_wide else None

        back = ft.IconButton(
            ft.Icons.ARROW_BACK, icon_color=INK if is_wide else ft.Colors.WHITE, tooltip="Back",
            on_click=in_background(on_back),
        ) if on_back else None
        page_heading.visible = bool(title) and is_wide and item != "home"
        page_heading.content = ft.Row([
            *([back] if back else []),
            ft.Text(title or "", size=28, color=INK, weight=ft.FontWeight.BOLD, expand=True),
        ]) if page_heading.visible else None
        page.appbar = ft.AppBar(
            title=ft.Text(menu.church or "FaithConnect" if item == "home" else title,
                          size=20, weight=ft.FontWeight.W_500),
            leading=back,
            automatically_imply_leading=False,
            center_title=False,
            bgcolor=NAVY,
            color=ft.Colors.WHITE,
        ) if title and not is_wide else None

        page.floating_action_button = action
        scroll = shown["scroll"]
        content.scroll = ft.ScrollMode.AUTO if scroll else None
        # A list of details as wide as a computer screen is hard to read.
        content.width = 760 if scroll and title and is_wide else None
        area.padding = ft.Padding.only(left=28, right=28, top=12, bottom=24) if (
            scroll and title and is_wide) else 24 if scroll and not shown["bare"] else 0
        side = 0 if scroll and not shown["bare"] else 16
        # A message leaves room for the floating button, which would cover it.
        status_box.padding = ft.Padding.only(
            left=side, right=170 if action else side, bottom=16 if action else 0)

    def count_waiting(item: str | None):
        """Bring the number of the open screen in the menu up to date."""
        today = date.today().isoformat()
        if item == "home":
            menu.counts = home.counts()
        elif item in ("rota", "family_rota"):
            # Both screens load the jobs of the whole family.
            screen = my_rota.my_rota if item == "rota" else my_rota.family_rota
            menu.counts["family_rota"] = sum(
                t["date"] >= today and state_of(t, today) == "ask" for t in screen.turns)
        elif item == "requests":
            menu.counts["requests"] = len(directory.requests)
        elif item == "family":
            menu.counts["family"] = sum(p["is_asked"] for p in directory.sharing.values())
        elif item == "signups":
            menu.counts["signups"] = len(signups.rows)
        elif item == "checks":
            menu.counts["checks"] = sum(c["needs_action"] for c in serving.checks)
        elif item == "services" and session["is_admin"]:
            menu.counts["services"] = len(rota.services_page.answers)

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

    def show_home(_e=None, done: str = ""):
        """`done` says what was just done."""
        home.draw()
        show_screen(home.view, "Home", scroll=False)
        if home.load(done):
            dress()
            page.update()

    def show_more(_e=None):
        show_screen(menu.more_view, "More", on_back=show_home)
        menu.draw_more()
        page.update()

    def show_members(_e=None):
        show_screen(
            members.list_view,
            "People with logins",
            on_back=show_home,
            action=ft.FloatingActionButton(
                content="Add a login",
                icon=ft.Icons.ADD,
                bgcolor=BLUE,
                foreground_color=ft.Colors.WHITE,
                shape=ft.StadiumBorder(),
                on_click=in_background(
                    lambda _e: duplicates.show_register(on_back=show_members)),
            ),
            scroll=False,
        )
        if members.load() and members.load_people():
            page.update()

    def show_member_removed(done: str):
        show_members()
        if session["token"]:  # None when the session ended and we were signed out
            set_status(done, ft.Colors.GREEN_700)

    def show_member_details(_e=None):
        show_screen(members.details_view, "Person details", on_back=show_members)

    def show_directory(_e=None, name: str = ""):
        directory.is_admin = session["is_admin"]
        show_screen(directory.search_view, "Church directory", on_back=show_home, scroll=False)
        if directory.load(name):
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

    def show_request(party_id: int):
        """Open a family request from the home screen."""
        show_requests()
        directory.open_request(party_id)

    def show_family_form(title: str):
        show_screen(directory.form_view, title, on_back=close_family_form)

    def close_family_form(_e=None):
        {
            "admin_family": show_admin_family,
            "my_family": show_my_family,
            "requests": show_requests,
        }[directory.form_parent]()

    def show_details_to_confirm():
        """Ask someone with a new login to check what others entered about them."""
        if directory.load_listing(only_to_confirm=True):
            show_screen(directory.listing_view, "Check your details", on_back=show_home)

    def show_confirmed():
        show_home(done="Thank you. Your details are saved.")

    def show_member_record(_e=None):
        if members.current:
            duplicates.show_member(members.current["userid"], on_back=show_member_details)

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
        on_open_record=show_member_record,
        on_open_person=lambda party_id: duplicates.show_person(party_id, on_back=show_members),
        on_removed=show_member_removed,
    )
    directory = DirectoryScreens(
        page, call_api, in_background,
        on_open_family=show_family, on_open_form=show_family_form,
        on_form_closed=close_family_form, on_manage_family=show_family_from_directory,
        on_compare=lambda pair: duplicates.show_compare(pair, on_back=close_family_form),
        on_confirmed=show_confirmed,
    )
    picker = PersonPicker(page, call_api, in_background, show_screen)
    rota = RotaScreens(page, call_api, in_background, show_screen, show_home, picker)
    my_rota = MemberRota(
        page, call_api, in_background, show_screen, show_home,
        show_family=in_background(lambda _e: show_my_family()))
    church = ChurchScreens(page, call_api, in_background, show_screen, show_home)
    serving = ServingScreens(page, call_api, in_background, show_screen, show_home, picker)
    duplicates = DuplicateScreens(page, call_api, in_background, show_screen, show_home)
    signups = SignupScreens(page, call_api, in_background, show_screen, show_home)

    def open_church(data: dict):
        """Open the home screen of the chosen church, with nothing left from another one."""
        forget()
        start_session(data)

    choice = ChurchChoice(page, call_api, in_background, show_screen, on_chosen=open_church)

    def leave_join():
        show_login()
        # Take the code out of the address bar.
        page.run_task(page.push_route, "/")

    join = JoinScreens(page, call_api, in_background, show_screen, on_sign_in=leave_join)

    def show_services(_e=None):
        # Admins have the same calendar, with the buttons to plan the rota.
        (rota if session["is_admin"] else my_rota).show_services()

    menu_screens = {
        "home": show_home, "services": show_services, "rota": my_rota.show_my_rota,
        "family_rota": my_rota.show_family_rota,
        "directory": show_directory, "more": show_more, "members": show_members,
        "register": lambda _e: duplicates.show_register(on_back=show_home),
        "invite": signups.show_invite, "signups": signups.show_list,
        "requests": show_requests, "checks": serving.show_checks, "roles": serving.show_roles,
        "duplicates": duplicates.show_list, "church": church.show_details,
        "family": show_my_family, "listing": show_my_listing,
        "change_church": lambda _e: choice.show(on_back=show_home),
        "logout": lambda _e: handle_logout(_e),
    }
    open_screen = {key: in_background(show) for key, show in menu_screens.items()}
    menu = Menu(open_screen)
    home = HomeScreen(
        page, call_api, in_background, open_screen, rota, my_rota, on_request=show_request,
        on_find=lambda name: show_directory(name=name), show_home=show_home,
    )

    def forget():
        """Clear everything that belongs to the login and its church."""
        session["token"] = None
        session["username"] = None
        session["role"] = "member"
        session["is_admin"] = False
        members.clear()
        for screens in (home, menu, directory, picker, rota, my_rota, church, serving, duplicates,
                        signups, choice):
            screens.clear()

    def handle_logout(_e):
        forget()
        login_password.value = ""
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

    def signed_in(data: dict):
        """Go on from the response of /login or /reset-password."""
        choice.churches = data.get("churches") or []
        if choice.is_needed:
            session["token"] = data["token"]
            choice.show()
        else:
            start_session(data)

    def start_session(data: dict):
        """Open the home screen of the church in `data`."""
        token = data.get("access_token") or data.get("token")
        is_admin = extract_is_admin(data)
        if not is_admin and token:
            with api_client() as client:
                is_admin = fetch_current_user_admin_status(client, token)

        session["token"] = token
        choice.churches, choice.now = data.get("churches") or [], data.get("tenant_id")
        menu.has_churches = choice.is_needed
        session["username"] = (data.get("user") or {}).get("username") or ""
        session["is_admin"] = is_admin
        session["role"] = "admin" if is_admin else "member"
        menu.is_admin = home.is_admin = is_admin
        menu.church = (data.get("tenant_name") or "").strip()
        home.first_name = ((data.get("user") or {}).get("firstname") or "").strip()
        show_home()
        if token and data.get("tenant_id"):
            show_details_to_confirm()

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
                    signed_in(resp.json())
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
                    signed_in(resp.json())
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
                "To get a login, scan your church's QR code or ask your church admin.",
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

    app_name = ft.Text("FaithConnect", size=28, weight=ft.FontWeight.BOLD)
    status_box = ft.Container(content=ft.Column([spinner, status_text], tight=True))
    page_heading = ft.Container(padding=ft.Padding.only(left=28, right=28, top=20, bottom=4))
    content = ft.Column(
        expand=True,
        controls=[
            app_name,
            auth_section,
            reset_view,
            home.view,
            menu.more_view,
            choice.view,
            members.list_view,
            members.details_view,
            *directory.views,
            picker.view,
            *rota.views,
            *my_rota.views,
            *church.views,
            *serving.views,
            *duplicates.views,
            *signups.views,
            *join.views,
            status_box,
        ],
        spacing=14,
    )

    area = ft.Container(content, expand=True)

    def resized(_e=None):
        # A phone can change size, as it hides its address bar, before the first screen is
        # open. That screen then fits the new size when it opens.
        if not shown:
            return
        dress()
        page.update()
        rota.resized()
        my_rota.resized()
        home.resized()
        signups.resized()

    page.on_resize = resized
    page.padding = 0
    page.add(ft.Row(
        [
            menu.side,
            ft.Column([page_heading, area], spacing=0, expand=True),
        ],
        spacing=0, expand=True, vertical_alignment=ft.CrossAxisAlignment.STRETCH,
    ))
    join_code = code_from_route(page.route)
    if join_code:
        in_background(join.open)(join_code)
    elif reset_token_from_route(page.route) is None:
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
