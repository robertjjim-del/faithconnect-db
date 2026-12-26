"""Start FaithConnect on a Windows PC. "Start FaithConnect.bat" runs this.

It stops copies that are still running, gets the newest version, and starts the
backend and the app. If a step fails it says why and starts nothing, so nobody
uses an old version by mistake. It needs only Python itself, because it runs
before the packages are installed.
"""

import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND_PORT = 8000
APP_PORT = 8550
PORTS = {BACKEND_PORT: "backend", APP_PORT: "app"}
# The exit code of a window whose FaithConnect was stopped by a newer window.
REPLACED = 15
UPDATED = "--updated"


class StartError(Exception):
    """Why FaithConnect can't start, in words for the person at the PC."""


def say(text: str = "") -> None:
    print(f"  {text}" if text else "", flush=True)


# --- Stop old copies ---
def processes() -> list[dict]:
    """Every running program: ProcessId, ParentProcessId, Name and CommandLine."""
    done = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
         "Get-CimInstance Win32_Process | "
         "Select-Object ProcessId, ParentProcessId, Name, CommandLine | "
         "ConvertTo-Json -Compress"],
        capture_output=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
    try:
        return json.loads(done.stdout)
    except ValueError:
        raise StartError("Windows did not say which programs are running.\n"
                         + done.stderr.strip()) from None


def listeners(netstat: str) -> dict[int, int]:
    """Who has our ports open, as port -> process id, from `netstat -ano`."""
    found = {}
    for line in netstat.splitlines():
        parts = line.split()
        # The state, LISTENING, is translated on some PCs. The empty far end is not.
        if len(parts) == 5 and parts[0] == "TCP" and parts[2].endswith(":0"):
            port = int(parts[1].rsplit(":", 1)[1])
            if port in PORTS:
                found[port] = int(parts[4])
    return found


def open_ports() -> dict[int, int]:
    done = subprocess.run(["netstat", "-ano"], capture_output=True, text=True, errors="replace")
    return listeners(done.stdout)


def old_copies(running: list[dict], owners: set[int], me: int) -> list[int]:
    """The process ids of FaithConnect copies, without this one."""
    by_id = {p["ProcessId"]: p for p in running}
    mine = set()
    while me in by_id and me not in mine:
        mine.add(me)
        me = by_id[me]["ParentProcessId"]

    pythons = {p["ProcessId"]: p["CommandLine"] or "" for p in running
               if p["Name"].lower().startswith("python") and p["ProcessId"] not in mine}
    old = {pid for pid, command in pythons.items() if is_ours(command)}
    # With --reload the backend runs in a second process that names only its parent. If
    # the parent is gone, Windows still gives the parent as the owner of the port.
    parents = old | {pid for pid in owners if pid not in by_id}
    for pid, command in pythons.items():
        child_of = re.search(r"multiprocessing.*parent_pid=(\d+)", command)
        if child_of and int(child_of[1]) in parents:
            old.add(pid)
    return sorted(old)


def is_ours(command: str) -> bool:
    if re.search(r"mobile_app\.py|start_app\.py", command):
        return True
    # Other projects can have an app.main too, but not on this port.
    port = re.search(r"--port[ =](\d+)", command)
    return "uvicorn" in command and "app.main:app" in command and (
        port is None or int(port[1]) == BACKEND_PORT)


def stop_old_copies() -> None:
    running = processes()
    old = old_copies(running, set(open_ports().values()), os.getpid())
    for pid in old:
        try:
            os.kill(pid, REPLACED)
        except OSError:
            pass  # It has just ended. If it is still there, the port check below says so.
    say("Stopped the copy that was still running." if old else "No old copy was running.")

    end = time.monotonic() + 10
    while busy := open_ports():
        if time.monotonic() > end:
            names = {p["ProcessId"]: p["Name"] for p in running}
            raise StartError("\n".join(
                f"Another program is using port {port}, which the {PORTS[port]} needs: "
                f"{names.get(pid, 'unknown')} (number {pid})."
                for port, pid in busy.items())
                + "\nRestart the PC, then double-click Start FaithConnect again.")
        time.sleep(0.5)


# --- Get the newest version ---
def git(*args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        raise StartError("Git is not installed on this PC, or Windows can't find it.") from None


def update() -> None:
    for args, problem in (
        (("switch", "main"), "Could not switch to the main version."),
        (("pull", "--ff-only", "origin", "main"), "Could not get the newest version."),
    ):
        done = git(*args)
        if done.returncode:
            if "unable to access" in done.stdout:
                problem += " Check that the PC is on the internet, then try again."
            raise StartError(f"{problem}\nGit said:\n{done.stdout.strip()}")


def install() -> None:
    done = subprocess.run(
        [sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
         "-r", "requirements.txt", "-r", "mobile_app/requirements.txt"], cwd=ROOT)
    if done.returncode:
        raise StartError("Could not install what FaithConnect needs. The reason is above.")


# --- Start ---
def wait_until_it_answers(name: str, process: subprocess.Popen, url: str) -> None:
    # Without the PC's proxy settings, which are for the internet.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    end = time.monotonic() + 120
    while time.monotonic() < end:
        if process.poll() is not None:
            raise StartError(f"The {name} stopped while it was starting. The reason is above.")
        try:
            with opener.open(url, timeout=5):
                return
        except (urllib.error.URLError, OSError):
            time.sleep(0.5)
    raise StartError(f"The {name} did not answer within 2 minutes.")


def wifi_address() -> str | None:
    """This PC's address on the Wi-Fi. Nothing is sent to find it."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("8.8.8.8", 80))
        except OSError:
            return None
        return probe.getsockname()[0]


def run() -> None:
    started: list[tuple[str, subprocess.Popen]] = []
    try:
        say("Starting the backend...")
        backend = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(BACKEND_PORT),
             "--no-access-log"], cwd=ROOT)
        started.append(("backend", backend))
        wait_until_it_answers("backend", backend, f"http://127.0.0.1:{BACKEND_PORT}/openapi.json")

        say("Starting the app...")
        # Flet would open http://0.0.0.0:8550, which browsers on Windows can't show.
        app = subprocess.Popen(
            [sys.executable, str(Path("mobile_app", "mobile_app.py")), "--web",
             "--host", "0.0.0.0", "--port", str(APP_PORT)],
            cwd=ROOT, env={**os.environ, "FLET_FORCE_WEB_SERVER": "true"})
        started.append(("app", app))
        wait_until_it_answers("app", app, f"http://127.0.0.1:{APP_PORT}/")

        wifi = wifi_address()
        # The QR code for registering holds the address that is open, so open the Wi-Fi one.
        address = f"http://{wifi or '127.0.0.1'}:{APP_PORT}"
        say()
        say("=" * 60)
        say("FaithConnect is running.")
        say()
        if wifi:
            say(f"On this PC, or a phone on the same Wi-Fi:  {address}")
        else:
            say(f"On this PC:  {address}")
            say("The PC is not on a network, so phones can't open it.")
        say()
        say("Keep this window open. Close it to stop FaithConnect.")
        say("=" * 60)
        say()
        webbrowser.open(address)

        while True:
            for name, process in started:
                if process.poll() is not None:
                    raise StartError(f"The {name} has stopped. Any reason is above.")
            time.sleep(1)
    finally:
        for _name, process in started:
            process.terminate()


def main() -> int:
    try:
        if UPDATED not in sys.argv:
            say()
            say("Starting FaithConnect. This can take a minute.")
            say()
            stop_old_copies()
            say("Getting the newest version...")
            before = Path(__file__).read_bytes()
            update()
            if Path(__file__).read_bytes() != before:
                # This file changed too, so carry on with the new one.
                return subprocess.call([sys.executable, __file__, UPDATED])
        say("Version: " + git("log", "-1", "--format=%h, %cd", "--date=format:%d/%m/%Y %H:%M")
            .stdout.strip())
        say("Checking what it needs...")
        install()
        run()
        return 0
    except StartError as problem:
        say()
        say("FaithConnect is NOT running.")
        for line in str(problem).splitlines():
            say(line)
        say()
        say("If you are stuck, send Claude a picture of this window.")
        say()
        return 1
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
