"""The backend and the app together, as one web service for hosting.

    python -m app.web

The app opens at `/` and the backend answers under `/api`. They need separate
addresses, because `/reset-password` is a page in the app and also a backend
route. Render starts this file, using the settings in `render.yaml`. For work
on your own computer, start the backend and the app separately instead.
"""

import asyncio
import os
import sys
from contextvars import ContextVar
from ipaddress import ip_address
from pathlib import Path

import flet_web.fastapi as flet_fastapi
import uvicorn
from flet_web.fastapi.flet_app_manager import app_manager

from app.main import app as api

# The app's files import each other by name, as they do when it runs by itself.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mobile_app"))
import mobile_app  # noqa: E402

PORT = int(os.getenv("PORT") or "10000")
# The address of the visitor whose connection to the app is being opened.
visitor_address: ContextVar[str] = ContextVar("visitor_address", default="")


class VisitorAddress:
    """Gives every request the visitor's own address, instead of the host's.

    Render passes visitors on through Cloudflare, which puts their address in
    `CF-Connecting-IP`. The app's own calls to the backend carry it in
    `X-Forwarded-For`. The limits on repeated attempts depend on it.

    Flet finds a visitor's open screen again only from the same address, but a phone
    changes its address when it moves between Wi-Fi and mobile data. So Flet gets the
    same address for everyone, and `keep_address` stores the real one. The long random
    session number that the browser keeps still ties a screen to its visitor.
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
            if scope["type"] == "websocket":
                visitor_address.set((scope.get("client") or ("",))[0])
                scope = {**scope, "client": ("127.0.0.1", 0)}
                send = send_while_open(send)
        await self.app(scope, receive, send)


def send_while_open(send):
    """Drop what is sent to a visitor who has just gone.

    An error there would stop Flet before it notes that the connection has closed, and
    the visitor could not get back to their screen.
    """
    async def send_or_drop(message) -> None:
        try:
            await send(message)
        except OSError:
            pass

    return send_or_drop


def keep_address(page) -> None:
    page.client_ip = visitor_address.get()


find_session = app_manager.get_session


async def find_free_session(session_id: str):
    """Find a visitor's open screen, once their old connection to it has closed.

    A page that is loaded again can connect before the old connection is gone. Flet
    would then start again with an empty screen.
    """
    for _ in range(20):
        session = await find_session(session_id)
        if session is None or session.connection is None:
            break
        await asyncio.sleep(0.1)
    return session


app_manager.get_session = find_free_session

# Flet's own FastAPI class starts and stops the app's sessions.
app = flet_fastapi.FastAPI(openapi_url=None)
app.add_middleware(VisitorAddress)


@app.get("/healthz")
def health() -> dict:
    """Render calls this to check that the service is running."""
    return {"status": "ok"}


mobile_app.API_BASE = f"http://127.0.0.1:{PORT}/api"
app.mount("/api", api)
app.mount("/", flet_fastapi.app(
    mobile_app.main, before_main=keep_address,
    app_name="FaithConnect", app_short_name="FaithConnect",
))


if __name__ == "__main__":
    # No access log, because it would record the password-reset links.
    uvicorn.run(app, host="0.0.0.0", port=PORT, access_log=False, proxy_headers=False)
