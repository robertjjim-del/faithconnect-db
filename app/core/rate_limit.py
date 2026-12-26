"""Limits on repeated attempts, kept in memory.

The counts are lost when the backend restarts, and are not shared between
processes. FaithConnect runs as one process. If it ever runs as several, move
the counts to a shared store such as the database.
"""

import math
import time
from collections import deque
from threading import Lock

from fastapi import HTTPException, status


class AttemptLimiter:
    """Allows `limit` attempts per key in any period of `minutes`."""

    # Old keys are cleared out when there are this many, so memory stays small.
    MAX_KEYS = 10_000

    def __init__(self, limit: int, minutes: int) -> None:
        self.limit = limit
        self.minutes = minutes
        self._attempts: dict[str, deque[float]] = {}
        self._lock = Lock()

    def add(self, key: str) -> None:
        """Count an attempt. Raises HTTP 429 if the key has no attempts left.

        Refused attempts are not counted, so a wait always ends.
        """
        now = time.monotonic()
        with self._lock:
            if len(self._attempts) >= self.MAX_KEYS:
                self._remove_old(now)
            attempts = self._attempts.setdefault(key, deque())
            while attempts and attempts[0] <= now - self.minutes * 60:
                attempts.popleft()
            if len(attempts) >= self.limit:
                wait = math.ceil(attempts[0] + self.minutes * 60 - now)
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Too many attempts. Please try again in {math.ceil(wait / 60)} min.",
                    headers={"Retry-After": str(wait)},
                )
            attempts.append(now)

    def take_back(self, key: str) -> None:
        """Uncount the latest attempt, because it was a genuine one."""
        with self._lock:
            if self._attempts.get(key):
                self._attempts[key].pop()

    def clear(self, key: str | None = None) -> None:
        """Forget the attempts of one key, or of every key."""
        with self._lock:
            if key is None:
                self._attempts.clear()
            else:
                self._attempts.pop(key, None)

    def _remove_old(self, now: float) -> None:
        oldest = now - self.minutes * 60
        self._attempts = {
            key: attempts
            for key, attempts in self._attempts.items()
            if attempts and attempts[-1] > oldest
        }


# The limits per address are higher, because a whole church can share one
# internet connection.
login_by_user = AttemptLimiter(10, minutes=15)
login_by_address = AttemptLimiter(50, minutes=15)
reset_email_by_user = AttemptLimiter(5, minutes=60)
reset_email_by_address = AttemptLimiter(30, minutes=60)
join_by_user = AttemptLimiter(5, minutes=60)
# Enough for a church where everyone registers at the end of one service.
join_by_address = AttemptLimiter(300, minutes=60)
join_number_by_user = AttemptLimiter(10, minutes=15)
ALL_LIMITERS = (
    login_by_user, login_by_address, reset_email_by_user, reset_email_by_address,
    join_by_user, join_by_address, join_number_by_user,
)
