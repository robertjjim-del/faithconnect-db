"""The backend and the app together, as one web service for hosting.

    python -m app.web

The app opens at `/` and the backend answers under `/api`. They need separate
addresses, because `/reset-password` is a page in the app and also a backend
route. Render starts this file, using the settings in `render.yaml`. For work
on your own computer, start the backend and the app separately instead.
"""

import os
import sys
from ipaddress import ip_address
from pathlib import Path

import flet_web.fastapi as flet_fastapi
import uvicorn

from app.main import app as api

# The app's files import each other by name, as they do when it runs by itself.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mobile_app"))
import mobile_app  # noqa: E402

PORT = int(os.getenv("PORT") or "10000")


class VisitorAddress:
    """Gives every request the visitor's own address, instead of the host's.

    Render passes visitors on through Cloudflare, which puts their address in
    `CF-Connecting-IP`. The app's own calls to the backend carry it in
    `X-Forwarded-For`. The limits on repeated attempts depend on it.
    """

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] in ("http", "websocket"):
            headers = dict(scope["headers"])
            address = headers.get(b"cf-connecting-ip") or headers.get(b"x-forwarded-for", b"")
            try:
                visitor = str(ip_address(address.decode("latin-1").split(",")[0].strip()))
            except ValueError:
                pass  # Keep the address of the connection.
            else:
                scope = {**scope, "client": (visitor, 0)}
        await self.app(scope, receive, send)


# Flet's own FastAPI class starts and stops the app's sessions.
app = flet_fastapi.FastAPI(openapi_url=None)
app.add_middleware(VisitorAddress)


@app.get("/healthz")
def health() -> dict:
    """Render calls this to check that the service is running."""
    return {"status": "ok"}


mobile_app.API_BASE = f"http://127.0.0.1:{PORT}/api"
app.mount("/api", api)
app.mount("/", flet_fastapi.app(mobile_app.main, app_name="FaithConnect", app_short_name="FaithConnect"))


if __name__ == "__main__":
    # Without a mail server, reset links would be written to the log instead.
    if not os.getenv("SMTP_HOST"):
        sys.exit("SMTP_HOST is missing. Add the email settings before starting the service.")
    # No access log, because it would record the password-reset links.
    uvicorn.run(app, host="0.0.0.0", port=PORT, access_log=False, proxy_headers=False)
