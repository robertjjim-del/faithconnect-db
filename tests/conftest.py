"""Test setup.

The tests need an empty, throwaway PostgreSQL database. They create and drop
tables in it, so they use TEST_DATABASE_URL and never DATABASE_URL from `.env`.

    pip install pytest -r requirements.txt -r mobile_app/requirements.txt
    TEST_DATABASE_URL=postgresql://localhost/faithconnect_test python -m pytest
"""

import os

import pytest

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
if not TEST_DATABASE_URL:
    pytest.exit("Set TEST_DATABASE_URL to a throwaway database.", returncode=1)
if "supabase" in TEST_DATABASE_URL:
    pytest.exit("TEST_DATABASE_URL points to Supabase. Use a throwaway one.", returncode=1)

# Set before any `app` import, because the app reads these once at import time.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough-for-hs256"


@pytest.fixture(autouse=True)
def no_earlier_attempts():
    """Start each test with every attempt limit unused."""
    from app.core.rate_limit import ALL_LIMITERS

    for limiter in ALL_LIMITERS:
        limiter.clear()
