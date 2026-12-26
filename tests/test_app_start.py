"""The app before its first screen is open."""

import sys
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).parents[1] / "mobile_app"))

import mobile_app  # noqa: E402


def test_a_window_that_changes_size_while_a_qr_code_opens():
    """A phone does this when it hides its address bar, before the church has loaded."""
    page = MagicMock(route="/join/grace-church-abcd2345", width=390, height=700)
    mobile_app.main(page)
    # The church is asked for in the background, which this page never does.
    page.on_resize(None)
