"""Errors that `app/main.py` turns into an answer for the app."""


class NotFoundError(Exception):
    """The record does not exist or is in another church. The message names it."""


class RefusedError(Exception):
    """The change is not allowed. The message is safe to show in the app."""
