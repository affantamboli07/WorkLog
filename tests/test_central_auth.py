import io
import json
import uuid
from unittest.mock import Mock

import pytest
from django.core.exceptions import PermissionDenied
from django.test import Client

from apps.accounts import firebase
from apps.accounts.models import User


@pytest.fixture
def google_claims(settings):
    settings.FIREBASE_PROJECT_ID = "test-project"
    return {
        "sub": "google-uid",
        "email": "emp@company.com",
        "email_verified": True,
        "iss": "https://securetoken.google.com/test-project",
        "aud": "test-project",
        "firebase": {"sign_in_provider": "google.com"},
        "auth_time": 1700000000,
    }


@pytest.fixture
def central_login(monkeypatch, employee_user, google_claims):
    def bind(token):
        employee_user.person_id = employee_user.person_id or uuid.uuid4()
        employee_user.firebase_uid = google_claims["sub"]
        employee_user.save(update_fields=["person_id", "firebase_uid"])
        return {"role": "employee", "person_id": str(employee_user.person_id)}

    monkeypatch.setattr("apps.accounts.views.verify_token", lambda token: google_claims)
    monkeypatch.setattr("apps.accounts.views.link_central_identity", bind)
    return google_claims


def post_login(client, **extra):
    return client.post(
        "/google-login/",
        data=json.dumps({"id_token": "test-token", **extra}),
        content_type="application/json",
    )


@pytest.mark.django_db
def test_first_login_binds_existing_account_without_creating(client, employee_user, central_login):
    before = User.objects.count()
    assert employee_user.firebase_uid is None
    assert post_login(client).status_code == 200
    employee_user.refresh_from_db()
    assert client.session["firebase_uid"] == employee_user.firebase_uid
    assert client.get("/profile/").status_code == 200
    assert User.objects.count() == before


@pytest.mark.django_db
def test_central_denial_does_not_create_or_link(client, employee_user, monkeypatch, google_claims):
    monkeypatch.setattr("apps.accounts.views.verify_token", lambda token: google_claims)

    def deny(token):
        raise PermissionDenied

    monkeypatch.setattr("apps.accounts.views.link_central_identity", deny)
    assert post_login(client).status_code == 403
    employee_user.refresh_from_db()
    assert employee_user.firebase_uid is None
    assert "_auth_user_id" not in client.session


@pytest.mark.django_db
def test_password_and_signup_paths_are_unavailable(client, employee_user, password):
    assert (
        client.post("/login/", {"username": employee_user.email, "password": password}).status_code
        == 405
    )
    assert not client.login(username=employee_user.email, password=password)
    assert client.get("/signup/").status_code == 404
    assert client.get("/django-admin/").status_code == 404


@pytest.mark.django_db
@pytest.mark.parametrize(
    "path",
    [
        "/profile/password/",
        "/manage/users/add/",
        "/manage/users/1/edit/",
        "/manage/users/1/delete/",
        "/manage/users/1/toggle-active/",
        "/manage/users/1/reset-password/",
        "/interns/add/",
        "/interns/1/reset-password/",
    ],
)
def test_central_account_mutations_denied(client, employee_user, path):
    client.force_login(employee_user)
    assert client.post(path, {"password": "ignored", "role": "ADMIN"}).status_code == 403


@pytest.mark.django_db
def test_profile_read_only(client, employee_user):
    client.force_login(employee_user)
    assert client.get("/profile/").status_code == 200
    assert client.post("/profile/", {"first_name": "Changed"}).status_code == 405
    employee_user.refresh_from_db()
    assert employee_user.first_name == "Rohan"


@pytest.mark.django_db
@pytest.mark.parametrize("change", ["disable", "uid", "email", "person", "reassigned"])
def test_existing_session_rejected_after_central_change(
    client, employee_user, central_login, change
):
    assert post_login(client).status_code == 200
    if change == "disable":
        employee_user.is_active = False
    elif change == "uid":
        employee_user.firebase_uid = "different-owner"
    elif change == "email":
        employee_user.email = "different@example.com"
    elif change == "reassigned":
        employee_user.person_id = uuid.uuid4()
    else:
        employee_user.person_id = None
    employee_user.save()
    assert client.get("/profile/").status_code == 302
    assert "_auth_user_id" not in client.session


@pytest.mark.django_db
def test_revoked_firebase_session_denied(client, employee_user, central_login, monkeypatch):
    assert post_login(client).status_code == 200
    monkeypatch.setattr("apps.accounts.middleware.firebase_session_valid", lambda *args: False)
    assert client.get("/profile/").status_code == 302


@pytest.mark.django_db
def test_unavailable_service_fails_closed(client, central_login, monkeypatch):
    assert post_login(client).status_code == 200

    def unavailable(*args):
        raise firebase.IdentityUnavailable

    monkeypatch.setattr("apps.accounts.middleware.firebase_session_valid", unavailable)
    assert client.get("/profile/").status_code == 503


def test_verifier_checks_revocation_and_valid_claims(monkeypatch, google_claims):
    app = object()
    monkeypatch.setattr(firebase, "firebase_app", lambda: app)
    verify = Mock(return_value=google_claims)
    monkeypatch.setattr(firebase.auth, "verify_id_token", verify)
    assert firebase.verify_token("token") == google_claims
    verify.assert_called_once_with("token", app=app, check_revoked=True)


@pytest.mark.parametrize(
    "disabled,verified,revoked,expected",
    [
        (False, True, False, True),
        (True, True, False, False),
        (False, False, False, False),
        (False, True, True, False),
    ],
)
def test_firebase_session_state(monkeypatch, disabled, verified, revoked, expected):
    from types import SimpleNamespace

    monkeypatch.setattr(firebase, "firebase_app", lambda: object())
    user = SimpleNamespace(
        disabled=disabled,
        email_verified=verified,
        email="emp@company.com",
        tokens_valid_after_timestamp=1700000001000 if revoked else 0,
    )
    monkeypatch.setattr(firebase.auth, "get_user", lambda *args, **kwargs: user)
    assert firebase.firebase_session_valid("uid", "emp@company.com", 1700000000) is expected


@pytest.mark.parametrize(
    "field,value",
    [
        ("email_verified", False),
        ("iss", "wrong"),
        ("aud", "wrong"),
        ("firebase", {"sign_in_provider": "password"}),
        ("sub", ""),
        ("auth_time", None),
    ],
)
def test_bad_claims_denied(monkeypatch, google_claims, field, value):
    monkeypatch.setattr(firebase, "firebase_app", lambda: object())
    google_claims[field] = value
    monkeypatch.setattr(firebase.auth, "verify_id_token", lambda *args, **kwargs: google_claims)
    with pytest.raises(PermissionDenied):
        firebase.verify_token("token")


def test_rpc_uses_caller_token_and_public_key(settings, monkeypatch):
    settings.SUPABASE_URL = "https://example.supabase.co"
    settings.SUPABASE_PUBLISHABLE_KEY = "public-test-key"

    def reply(request, timeout):
        assert request.full_url.endswith("/rest/v1/rpc/ems_session")
        assert request.get_header("Authorization") == "Bearer caller-token"
        assert request.get_header("Apikey") == "public-test-key"
        return io.BytesIO(b'{"role":"intern","person_id":"test-id"}')

    monkeypatch.setattr(firebase, "urlopen", reply)
    assert firebase.link_central_identity("caller-token")["role"] == "intern"


@pytest.mark.django_db
def test_login_csrf_protected():
    client = Client(enforce_csrf_checks=True)
    assert post_login(client).status_code == 403


@pytest.mark.django_db
def test_external_redirect_denied(client, central_login):
    response = post_login(client, next="https://attacker.example/")
    assert response.status_code == 200
    assert response.json()["redirect_url"] == "/"


@pytest.mark.django_db
@pytest.mark.parametrize("payload", ["[]", "null", '{"id_token":123}', "{}"])
def test_malformed_login_payload(client, payload):
    assert (
        client.post("/google-login/", data=payload, content_type="application/json").status_code
        == 400
    )


@pytest.mark.django_db
def test_firebase_recheck_throttled_within_window_and_rechecked_after_expiry(
    client, settings, employee_user, central_login, monkeypatch
):
    settings.FIREBASE_SESSION_RECHECK_SECONDS = 60
    calls = []
    now = [1000]

    def fake_valid(*args):
        calls.append(args)
        return True

    monkeypatch.setattr("apps.accounts.middleware.firebase_session_valid", fake_valid)
    monkeypatch.setattr("time.time", lambda: now[0])

    assert post_login(client).status_code == 200
    # Within 60s window -> skips redundant Firebase API call
    now[0] = 1010
    assert client.get("/profile/").status_code == 200
    assert len(calls) == 0

    # DB-side deactivation is STILL enforced immediately even within the 60s window
    employee_user.is_active = False
    employee_user.save(update_fields=["is_active"])
    assert client.get("/profile/").status_code == 302
    assert len(calls) == 0

    # Re-activate and log in again, then advance time past the 60s window
    employee_user.is_active = True
    employee_user.save(update_fields=["is_active"])
    now[0] = 1020
    assert post_login(client).status_code == 200
    now[0] = 1085
    assert client.get("/profile/").status_code == 200
    assert len(calls) == 1
