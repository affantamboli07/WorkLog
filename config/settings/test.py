"""Isolated test settings — always uses fast SQLite, never touches live Supabase."""

from .dev import *  # noqa: F403

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}
