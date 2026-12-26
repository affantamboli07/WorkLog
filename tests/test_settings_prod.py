import importlib
import sys

import pytest
from django.core.exceptions import ImproperlyConfigured


def _reload_prod_settings():
    for mod_name in ("config.settings.prod", "config.settings.base"):
        sys.modules.pop(mod_name, None)
    return importlib.import_module("config.settings.prod")


class TestProdSettings:
    def test_production_preserves_postgres_options(self, monkeypatch):
        monkeypatch.setenv("SECRET_KEY", "s" * 64)
        monkeypatch.setenv(
            "DATABASE_URL", "postgresql://test:unused@db.example.invalid:5432/postgres"
        )
        monkeypatch.setenv("PGOPTIONS", "-c search_path=ems,pg_catalog")
        monkeypatch.setenv("ALLOWED_HOSTS", "worklog.example.com")
        prod = _reload_prod_settings()
        assert prod.DATABASES["default"]["OPTIONS"]["options"] == "-c search_path=ems,pg_catalog"

    def test_missing_secret_key_raises(self, monkeypatch):
        monkeypatch.delenv("SECRET_KEY", raising=False)
        monkeypatch.setenv("DATABASE_URL", "sqlite:///tmp.db")
        monkeypatch.setenv("ALLOWED_HOSTS", "worklog.example.com")
        with pytest.raises(ImproperlyConfigured, match="SECRET_KEY"):
            _reload_prod_settings()

    def test_short_or_insecure_secret_key_raises(self, monkeypatch):
        monkeypatch.setenv("SECRET_KEY", "django-insecure-" + "x" * 60)
        monkeypatch.setenv("DATABASE_URL", "sqlite:///tmp.db")
        monkeypatch.setenv("ALLOWED_HOSTS", "worklog.example.com")
        with pytest.raises(ImproperlyConfigured, match="SECRET_KEY"):
            _reload_prod_settings()

        monkeypatch.setenv("SECRET_KEY", "too-short-secret-key")
        with pytest.raises(ImproperlyConfigured, match="SECRET_KEY"):
            _reload_prod_settings()

    def test_missing_database_url_raises(self, monkeypatch):
        monkeypatch.setenv("SECRET_KEY", "s" * 64)
        monkeypatch.delenv("DATABASE_URL", raising=False)
        monkeypatch.setenv("ALLOWED_HOSTS", "worklog.example.com")
        with pytest.raises(ImproperlyConfigured, match="DATABASE_URL"):
            _reload_prod_settings()

    def test_missing_allowed_hosts_raises(self, monkeypatch):
        monkeypatch.setenv("SECRET_KEY", "s" * 64)
        monkeypatch.setenv("DATABASE_URL", "sqlite:///tmp.db")
        monkeypatch.delenv("ALLOWED_HOSTS", raising=False)
        with pytest.raises(ImproperlyConfigured, match="ALLOWED_HOSTS"):
            _reload_prod_settings()

    def test_valid_prod_settings_enable_security_hardening(self, monkeypatch):
        monkeypatch.setenv("SECRET_KEY", "a" * 64)
        monkeypatch.setenv("DATABASE_URL", "sqlite:///tmp.db")
        monkeypatch.setenv("ALLOWED_HOSTS", "worklog.example.com,www.worklog.example.com")
        monkeypatch.delenv("SECURE_SSL_REDIRECT", raising=False)

        prod = _reload_prod_settings()
        assert prod.DEBUG is False
        assert prod.ALLOWED_HOSTS == ["worklog.example.com", "www.worklog.example.com"]
        assert prod.SECURE_SSL_REDIRECT is True
        assert prod.SESSION_COOKIE_SECURE is True
        assert prod.CSRF_COOKIE_SECURE is True
        assert prod.SECURE_HSTS_SECONDS == 31536000
        assert prod.SECURE_HSTS_PRELOAD is True
        assert prod.SECURE_CONTENT_TYPE_NOSNIFF is True
        assert prod.SECURE_REFERRER_POLICY == "same-origin"
        assert prod.X_FRAME_OPTIONS == "DENY"
