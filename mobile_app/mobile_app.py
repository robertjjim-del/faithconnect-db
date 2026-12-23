import flet as ft
import httpx

# On Windows desktop / local preview use http://127.0.0.1:8000
# On a real phone on the same Wi-Fi, use http://<YOUR-PC-IP>:8000
API_BASE = "http://127.0.0.1:8000"

LOGIN_PATH = "/login"
REGISTER_PATH = "/register"
FORGOT_PASSWORD_PATH = "/forgot-password"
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
        "name": full_name or username,
        "role": f"Role: {role}",
    }


def main(page: ft.Page):
    page.title = "FaithConnect"
    page.theme_mode = ft.ThemeMode.LIGHT
    page.padding = 24
    page.scroll = ft.ScrollMode.AUTO

    # Mobile-friendly width when previewing on Windows
    page.window.width = 400
    page.window.height = 780

    # Simple in-memory session state
    session = {
        "token": None,
        "username": None,
        "role": "member",
        "is_admin": False,
        "labels": {"welcome": "", "name": "", "role": ""},
    }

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

    # --- Welcome / Home Controls ---
    welcome_church_text = ft.Text("", size=24, weight=ft.FontWeight.BOLD)
    welcome_user_text = ft.Text("", size=16, color=ft.Colors.BLUE_GREY_700)
    role_badge_text = ft.Text("", size=13, weight=ft.FontWeight.W_600)

    def set_status(message: str, color=ft.Colors.BLUE_GREY_700):
        status_text.value = message
        status_text.color = color
        page.update()

    def validate_password_match(_e=None):
        p1 = reg_password.value or ""
        p2 = reg_password_confirm.value or ""

        if p2 and p1 != p2:
            reg_password_confirm.error_text = "Passwords do not match"
        else:
            reg_password_confirm.error_text = None

        page.update()

    reg_password.on_change = validate_password_match
    reg_password_confirm.on_change = validate_password_match

    def show_login(_e=None):
        home_view.visible = False
        admin_register_view.visible = False
        auth_section.visible = True
        login_view.visible = True
        forgot_view.visible = False
        set_status("")

    def show_forgot_password(_e=None):
        home_view.visible = False
        admin_register_view.visible = False
        auth_section.visible = True
        login_view.visible = False
        forgot_view.visible = True
        if login_username.value and login_username.value.strip():
            forgot_email.value = login_username.value.strip()
        set_status("")

    def show_home(_e=None):
        auth_section.visible = False
        forgot_view.visible = False
        admin_register_view.visible = False
        home_view.visible = True
        welcome_church_text.value = session["labels"]["welcome"]
        welcome_user_text.value = session["labels"]["name"]
        role_badge_text.value = session["labels"]["role"]
        role_badge_text.color = (
            ft.Colors.INDIGO_700 if session["is_admin"] else ft.Colors.BLUE_GREY_600
        )
        admin_register_btn.visible = session["is_admin"]
        set_status("")

    def show_admin_register(_e=None):
        if not session["is_admin"]:
            show_home()
            set_status("Access denied: Only admins can register new users.", ft.Colors.RED_700)
            return
        auth_section.visible = False
        home_view.visible = False
        admin_register_view.visible = True
        set_status("")

    def handle_logout(_e):
        session["token"] = None
        session["username"] = None
        session["role"] = "member"
        session["is_admin"] = False
        session["labels"] = {"welcome": "", "name": "", "role": ""}
        login_password.value = ""
        reg_username.value = ""
        reg_password.value = ""
        reg_password_confirm.value = ""
        reg_password_confirm.error_text = None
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
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(f"{API_BASE}{LOGIN_PATH}", json=payload)

                if resp.is_success:
                    data = (
                        resp.json()
                        if "application/json" in resp.headers.get("content-type", "")
                        else {}
                    )
                    token = data.get("access_token") or data.get("token")
                    is_admin = extract_is_admin(data)
                    if not is_admin and token:
                        is_admin = fetch_current_user_admin_status(client, token)

                    session["token"] = token
                    session["username"] = login_username.value.strip()
                    session["is_admin"] = is_admin
                    session["role"] = "admin" if is_admin else "member"
                    session["labels"] = home_labels(data, session["username"], is_admin)
                    login_password.value = ""
                    show_home()
                else:
                    set_status(
                        f"Login failed ({resp.status_code}):\n{resp.text}",
                        ft.Colors.RED_700,
                    )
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

        reg_username.error_text = None
        reg_password.error_text = None
        reg_password_confirm.error_text = None

        if not username:
            reg_username.error_text = "Username is required"
            set_status("Username and both password fields are required.", ft.Colors.RED_700)
            page.update()
            return

        if not password or not password_confirm:
            if not password:
                reg_password.error_text = "Temporary password is required"
            if not password_confirm:
                reg_password_confirm.error_text = "Please confirm the password"
            set_status("Username and both password fields are required.", ft.Colors.RED_700)
            page.update()
            return

        if password != password_confirm:
            reg_password_confirm.error_text = "Passwords do not match"
            set_status("Passwords do not match. Please re-enter both entries.", ft.Colors.RED_700)
            page.update()
            return

        if len(password) < 8:
            reg_password.error_text = "Must be at least 8 characters"
            set_status("Password must be at least 8 characters long.", ft.Colors.RED_700)
            page.update()
            return

        spinner.visible = True
        set_status("Creating member account...")

        payload = {
            "username": username,
            "password": password,
            "firstname": (reg_firstname.value or "").strip() or None,
            "lastname": (reg_lastname.value or "").strip() or None,
        }

        headers = {}
        if session["token"]:
            headers["Authorization"] = f"Bearer {session['token']}"

        try:
            with httpx.Client(timeout=10.0) as client:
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
                reg_password_confirm.error_text = None
                reg_firstname.value = ""
                reg_lastname.value = ""
            else:
                set_status(
                    f"Error ({resp.status_code}):\n{resp.text}",
                    ft.Colors.RED_700,
                )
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
            with httpx.Client(timeout=10.0) as client:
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
                set_status(
                    f"Request failed ({resp.status_code}):\n{resp.text}",
                    ft.Colors.RED_700,
                )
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
                    on_click=handle_login,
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
                    on_click=handle_forgot_password,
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

    admin_register_btn = ft.Button(
        content=ft.Text("Admin: Register User"),
        icon=ft.Icons.PERSON_ADD,
        on_click=show_admin_register,
        visible=False,
    )

    home_view = ft.Column(
        controls=[
            ft.Divider(),
            ft.Icon(ft.Icons.CHURCH, size=56, color=ft.Colors.BLUE_700),
            welcome_church_text,
            welcome_user_text,
            role_badge_text,
            ft.Container(height=8),
            admin_register_btn,
            ft.Button(
                content=ft.Text("Logout"),
                icon=ft.Icons.LOGOUT,
                on_click=handle_logout,
            ),
        ],
        spacing=12,
        visible=False,
    )

    admin_register_view = ft.Column(
        controls=[
            ft.Divider(),
            ft.Row(
                controls=[
                    ft.Icon(ft.Icons.ADMIN_PANEL_SETTINGS, color=ft.Colors.INDIGO_700),
                    ft.Text("Admin: Register New Member", size=20, weight=ft.FontWeight.W_600),
                ],
                spacing=8,
            ),
            ft.Text(
                "Create a user ID and temporary password to share with the member.",
                size=13,
                color=ft.Colors.GREY_700,
            ),
            reg_username,
            reg_password,
            reg_password_confirm,
            reg_firstname,
            reg_lastname,
            ft.Container(
                content=ft.Button(
                    content=ft.Text("Create Member Account"),
                    icon=ft.Icons.PERSON_ADD,
                    on_click=handle_register,
                ),
                width=350,
            ),
            ft.TextButton(
                "Back to Home",
                icon=ft.Icons.ARROW_BACK,
                on_click=show_home,
            ),
        ],
        spacing=12,
        visible=False,
    )

    page.add(
        ft.Column(
            controls=[
                ft.Text("FaithConnect", size=28, weight=ft.FontWeight.BOLD),
                auth_section,
                home_view,
                admin_register_view,
                spinner,
                status_text,
            ],
            spacing=14,
        )
    )


if __name__ == "__main__":
    ft.run(main)