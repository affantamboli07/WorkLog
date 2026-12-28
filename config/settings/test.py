"""Isolated test settings — always uses fast SQLite, never touches live Supabase."""

from .dev import *  # noqa: F403

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

# Verify Firebase session state on every request during tests unless overridden.
FIREBASE_SESSION_RECHECK_SECONDS = 0
