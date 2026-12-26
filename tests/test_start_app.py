"""Which programs "Start FaithConnect.bat" stops before it starts."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from start_app import listeners, old_copies  # noqa: E402

SPAWNED = '"python.exe" "-c" "from multiprocessing.spawn import spawn_main; ' \
    'spawn_main(parent_pid={}, pipe_handle=456)" "--multiprocessing-fork"'


def program(pid, command, name="python.exe", parent=1):
    return {"ProcessId": pid, "ParentProcessId": parent, "Name": name, "CommandLine": command}


def test_backend_and_app_are_stopped():
    running = [
        program(10, "python -m uvicorn app.main:app --reload"),
        program(11, SPAWNED.format(10), parent=10),
        program(12, r"python mobile_app\mobile_app.py --web --host 0.0.0.0"),
    ]
    assert old_copies(running, {10, 12}, me=99) == [10, 11, 12]


def test_a_backend_left_behind_by_its_parent_is_stopped():
    """Windows gives the port to the parent, 10, which has ended."""
    running = [program(11, SPAWNED.format(10)), program(21, SPAWNED.format(20))]
    assert old_copies(running, {10}, me=99) == [11]


def test_other_programs_are_left_alone():
    running = [
        program(30, "python -m spyder"),
        program(31, "python -m uvicorn app.main:app --port 9000"),
        program(32, r"notepad.exe mobile_app\mobile_app.py", name="notepad.exe"),
        program(33, None, name="System"),
        program(34, "python -m http.server 8000"),
    ]
    assert old_copies(running, {34}, me=99) == []


def test_this_window_is_left_alone_and_an_earlier_one_is_stopped():
    """In a .venv, python.exe starts a second one with the same command."""
    command = r".venv\Scripts\python.exe scripts\start_app.py"
    running = [
        program(40, "cmd /c start", name="cmd.exe"),
        program(41, command, parent=40),
        program(42, command, parent=41),
        program(51, command, parent=50),
    ]
    assert old_copies(running, set(), me=42) == [51]


def test_who_has_the_ports_open():
    netstat = """
  Proto  Local Address          Foreign Address        State           PID
  TCP    0.0.0.0:8550           0.0.0.0:0              LISTENING       12
  TCP    127.0.0.1:8000         0.0.0.0:0              ABHÖREN         10
  TCP    127.0.0.1:8000         127.0.0.1:52000        ESTABLISHED     10
  TCP    [::]:445               [::]:0                 LISTENING       4
  UDP    0.0.0.0:8550           *:*                                    77
"""
    assert listeners(netstat) == {8550: 12, 8000: 10}
