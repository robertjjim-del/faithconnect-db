"""Leaving the app on a phone, such as to read an email, and coming back to it."""

import asyncio
import sys
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app import web

sys.path.insert(0, str(Path(__file__).parents[1] / "mobile_app"))

import join_screens  # noqa: E402

TICKET = {"status": "check_email", "ticket": "signed"}


# --- The page that the QR code opens ---
class Browser:
    """One phone. `open` is a page that starts again, with only the browser's storage left."""

    def __init__(self, monkeypatch):
        self.kept = kept = {}

        class Storage:
            async def set(self, key, value):
                kept[key] = value

            async def get(self, key):
                return kept.get(key)

            async def remove(self, key):
                kept.pop(key, None)

        monkeypatch.setattr(join_screens.ft, "SharedPreferences", Storage)

    def open(self, code="grace-abcd2345"):
        def run_task(work):
            done = Future()
            done.set_result(asyncio.run(work()))
            return done

        def call_api(method, path, _body=None):
            if method == "GET":
                return {"church": "Grace"}
            return {"has_login": False} if path.endswith("/confirm") else TICKET

        join = join_screens.JoinScreens(
            MagicMock(run_task=run_task), call_api, lambda handler: handler,
            show_screen=lambda *_a, **_k: None, on_sign_in=None)
        join.open(code)
        return join


@pytest.fixture
def browser(monkeypatch):
    return Browser(monkeypatch)


def fill(join):
    join.first.value, join.last.value, join.email.value = "Asha", "Trial", "asha@example.com"
    join.password.value, join.adult.value = "a long password", True


def shows(join, words):
    return words in repr(join.view.controls)


def test_the_code_can_be_entered_after_the_page_starts_again(browser):
    join = browser.open()
    fill(join)
    join._send()
    assert "a long password" not in str(browser.kept)

    back = browser.open()
    assert shows(back, "Check your email") and shows(back, "asha@example.com")
    back.number.value = "123456"
    back._confirm()
    assert shows(back, "Thank you, Asha")
    # The next person with this phone finds nothing.
    assert browser.kept == {}


def test_a_new_code_needs_the_password_again(browser):
    join = browser.open()
    fill(join)
    join._send()
    back = browser.open()
    back._send_again()
    assert shows(back, "type your password again")
    assert (back.first.value, back.email.value, back.adult.value) == (
        "Asha", "asha@example.com", True)


def test_what_was_typed_is_kept_for_an_hour(browser, monkeypatch):
    join = browser.open()
    fill(join)
    join._keep()
    assert browser.open().last.value == "Trial"
    now = join_screens.time.time()
    monkeypatch.setattr(join_screens.time, "time", lambda: now + 61 * 60)
    assert browser.open().last.value == ""
    assert browser.kept == {}


def test_another_church_starts_empty(browser):
    join = browser.open()
    fill(join)
    join._keep()
    assert browser.open("hope-abcd2345").first.value == ""


def test_an_old_code_is_not_asked_for(browser, monkeypatch):
    join = browser.open()
    fill(join)
    join._send()
    now = join_screens.time.time()
    monkeypatch.setattr(join_screens.time, "time", lambda: now + 16 * 60)
    back = browser.open()
    assert shows(back, "Create your login") and back.first.value == "Asha"


# --- Every screen ---
def test_a_new_address_does_not_lose_the_screen():
    """Flet looks for a visitor's screen by address, and a phone changes its address."""
    seen = []

    async def flet(scope, _receive, send):
        page = SimpleNamespace(client_ip="")
        web.keep_address(page)
        seen.append((scope["client"][0], page.client_ip))
        await send({"type": "websocket.send"})

    async def gone(_message):
        raise OSError

    for address in (b"203.0.113.5", b"198.51.100.7"):
        scope = {"type": "websocket", "client": ("10.0.0.1", 1),
                 "headers": [(b"cf-connecting-ip", address)]}
        asyncio.run(web.VisitorAddress(flet)(scope, None, gone))
    assert seen == [("127.0.0.1", "203.0.113.5"), ("127.0.0.1", "198.51.100.7")]


def test_a_page_that_loads_again_waits_for_the_old_connection(monkeypatch):
    session = SimpleNamespace(connection="old")

    async def find(_id):
        return session

    monkeypatch.setattr(web, "find_session", find)

    async def load_again():
        asyncio.get_running_loop().call_later(0.2, setattr, session, "connection", None)
        return await web.app_manager.get_session("x")

    assert asyncio.run(load_again()).connection is None
