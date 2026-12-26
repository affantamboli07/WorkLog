import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from apps.accounts.models import User


@pytest.mark.django_db
class TestUserModel:
    def test_superuser_is_admin_role(self, superuser):
        assert superuser.role == User.Role.ADMIN
        assert superuser.is_admin_role is True
        assert superuser.is_employee_role is False

    def test_superuser_with_employee_role_still_admin(self, superuser):
        superuser.role = User.Role.EMPLOYEE
        superuser.save()
        assert superuser.is_admin_role is True

    def test_intern_has_mentor_and_employee_role(self, intern_user, employee_user):
        assert intern_user.is_intern is True
        assert intern_user.is_employee_role is True
        assert intern_user.mentor == employee_user

    def test_user_cannot_mentor_self(self, intern_user):
        intern_user.mentor = intern_user
        with pytest.raises(ValidationError):
            intern_user.full_clean()

    def test_non_intern_clears_mentor_on_clean(self, employee_user, other_employee):
        employee_user.mentor = other_employee
        employee_user.full_clean()
        assert employee_user.mentor is None


@pytest.mark.django_db
class TestAuthentication:
    def test_anonymous_redirected_to_login(self, client):
        resp = client.get(reverse("profile"))
        assert resp.status_code == 302
        assert reverse("login") in resp.url

    def test_active_user_can_login_and_logout(self, client, employee_user, password):
        resp = client.post(
            reverse("login"),
            {"username": employee_user.email, "password": password},
        )
        assert resp.status_code == 302
        assert resp.url == reverse("home")

        logout_resp = client.post(reverse("logout"))
        assert logout_resp.status_code == 302
        assert logout_resp.url == reverse("login")

    def test_deactivated_user_cannot_login(self, client, employee_user, password):
        employee_user.is_active = False
        employee_user.save()

        resp = client.post(
            reverse("login"),
            {"username": employee_user.email, "password": password},
        )
        assert resp.status_code == 200
        assert "_auth_user_id" not in client.session


@pytest.mark.django_db
class TestProfileAndPassword:
    def test_user_can_update_profile(self, client, employee_user):
        client.force_login(employee_user)
        resp = client.post(
            reverse("profile"),
            {
                "first_name": "Rohan",
                "last_name": "Sharma",
                "department": "Platform",
                "designation": "Senior Backend Engineer",
            },
        )
        assert resp.status_code == 302
        employee_user.refresh_from_db()
        assert employee_user.last_name == "Sharma"
        assert employee_user.department == "Platform"

    def test_intern_profile_displays_mentor(self, client, intern_user, employee_user):
        client.force_login(intern_user)
        resp = client.get(reverse("profile"))
        assert resp.status_code == 200
        assert employee_user.email.encode() in resp.content

    def test_user_can_change_password(self, client, employee_user, password):
        client.force_login(employee_user)
        new_pw = "NewStrongPass456!"
        resp = client.post(
            reverse("password_change"),
            {
                "old_password": password,
                "new_password1": new_pw,
                "new_password2": new_pw,
            },
        )
        assert resp.status_code == 302
        employee_user.refresh_from_db()
        assert employee_user.check_password(new_pw)


@pytest.mark.django_db
class TestAdminUserManagement:
    def test_employee_gets_403_on_user_management(self, client, employee_user):
        client.force_login(employee_user)
        assert client.get(reverse("user_list")).status_code == 403
        assert client.get(reverse("user_create")).status_code == 403

    def test_intern_gets_403_on_user_management(self, client, intern_user):
        client.force_login(intern_user)
        assert client.get(reverse("user_list")).status_code == 403

    def test_admin_can_list_and_filter_users(
        self, client, admin_user, employee_user, intern_user
    ):
        client.force_login(admin_user)
        resp = client.get(reverse("user_list"), {"role": User.Role.INTERN})
        assert resp.status_code == 200
        assert intern_user.email.encode() in resp.content
        assert employee_user.email.encode() not in resp.content

    def test_admin_can_create_intern_with_mentor(self, client, admin_user, employee_user):
        client.force_login(admin_user)
        resp = client.post(
            reverse("user_create"),
            {
                "email": "newintern@company.com",
                "first_name": "Neha",
                "last_name": "Patel",
                "role": User.Role.INTERN,
                "department": "Engineering",
                "designation": "Frontend Intern",
                "mentor": employee_user.pk,
                "password": "InitPassword123!",
                "is_active": "on",
            },
        )
        assert resp.status_code == 302
        created = User.objects.get(email="newintern@company.com")
        assert created.role == User.Role.INTERN
        assert created.mentor == employee_user
        assert created.check_password("InitPassword123!")

    def test_admin_can_edit_user_and_clear_mentor_on_promotion(
        self, client, admin_user, intern_user
    ):
        client.force_login(admin_user)
        resp = client.post(
            reverse("user_edit", args=[intern_user.pk]),
            {
                "email": intern_user.email,
                "first_name": intern_user.first_name,
                "last_name": intern_user.last_name,
                "role": User.Role.EMPLOYEE,
                "department": "Engineering",
                "designation": "Junior Engineer",
                "mentor": intern_user.mentor_id,
            },
        )
        assert resp.status_code == 302
        intern_user.refresh_from_db()
        assert intern_user.role == User.Role.EMPLOYEE
        assert intern_user.mentor is None

    def test_admin_can_toggle_other_user_active_status(self, client, admin_user, employee_user):
        client.force_login(admin_user)
        url = reverse("user_toggle_active", args=[employee_user.pk])

        assert client.get(url).status_code == 405

        resp = client.post(url)
        assert resp.status_code == 302
        employee_user.refresh_from_db()
        assert employee_user.is_active is False

        client.post(url)
        employee_user.refresh_from_db()
        assert employee_user.is_active is True

    def test_admin_cannot_deactivate_self(self, client, admin_user):
        client.force_login(admin_user)
        resp = client.post(reverse("user_toggle_active", args=[admin_user.pk]))
        assert resp.status_code == 302
        admin_user.refresh_from_db()
        assert admin_user.is_active is True


@pytest.mark.django_db
class TestFirebaseGoogleSignIn:
    def test_login_page_hides_google_button_when_unconfigured(self, client, settings):
        settings.FIREBASE_API_KEY = ""
        settings.FIREBASE_AUTH_DOMAIN = ""
        settings.FIREBASE_PROJECT_ID = ""
        settings.FIREBASE_APP_ID = ""
        resp = client.get(reverse("login"))
        assert resp.status_code == 200
        assert b"wl-google-login-btn" not in resp.content

    def test_login_page_shows_google_button_when_configured(self, client, settings):
        settings.FIREBASE_API_KEY = "test-api-key"
        settings.FIREBASE_AUTH_DOMAIN = "test.firebaseapp.com"
        settings.FIREBASE_PROJECT_ID = "test-project"
        settings.FIREBASE_APP_ID = "1:123:web:abc"
        resp = client.get(reverse("login"))
        assert resp.status_code == 200
        assert b"wl-google-login-btn" in resp.content
        assert b"Sign in with Google" in resp.content

    def test_google_login_authenticates_synced_active_user_by_firebase_uid(
        self, client, settings, employee_user, monkeypatch
    ):
        import uuid

        settings.FIREBASE_PROJECT_ID = "test-project"
        employee_user.person_id = uuid.uuid4()
        employee_user.person_code = "EMP-001"
        employee_user.firebase_uid = "fb-uid-123"
        employee_user.must_change_password = True
        employee_user.save()

        monkeypatch.setattr(
            "apps.accounts.views._verify_firebase_id_token",
            lambda token: {
                "sub": "fb-uid-123",
                "email": employee_user.email,
                "email_verified": True,
            },
        )
        resp = client.post(
            reverse("google_login"),
            data='{"id_token": "valid-token"}',
            content_type="application/json",
        )
        assert resp.status_code == 200
        assert resp.json()["ok"] is True
        assert "_auth_user_id" in client.session
        employee_user.refresh_from_db()
        assert employee_user.must_change_password is False

    def test_google_login_blocks_unlinked_user_and_never_auto_creates(
        self, client, settings, monkeypatch
    ):
        settings.FIREBASE_PROJECT_ID = "test-project"
        initial_count = User.objects.count()

        monkeypatch.setattr(
            "apps.accounts.views._verify_firebase_id_token",
            lambda token: {
                "sub": "fb-uid-unknown",
                "email": "outsider@gmail.com",
                "email_verified": True,
            },
        )
        resp = client.post(
            reverse("google_login"),
            data='{"id_token": "valid-token"}',
            content_type="application/json",
        )
        assert resp.status_code == 403
        assert "_auth_user_id" not in client.session
        assert User.objects.count() == initial_count

    def test_google_login_never_falls_back_to_email_or_assigns_firebase_uid(
        self, client, settings, employee_user, monkeypatch
    ):
        import uuid

        settings.FIREBASE_PROJECT_ID = "test-project"
        employee_user.person_id = uuid.uuid4()
        employee_user.firebase_uid = None
        employee_user.save()

        monkeypatch.setattr(
            "apps.accounts.views._verify_firebase_id_token",
            lambda token: {
                "sub": "fb-uid-should-not-bind",
                "email": employee_user.email,
                "email_verified": True,
            },
        )
        resp = client.post(
            reverse("google_login"),
            data='{"id_token": "valid-token"}',
            content_type="application/json",
        )
        assert resp.status_code == 403
        assert "_auth_user_id" not in client.session
        employee_user.refresh_from_db()
        assert employee_user.firebase_uid is None

    def test_google_login_blocks_user_without_person_id(
        self, client, settings, employee_user, monkeypatch
    ):
        settings.FIREBASE_PROJECT_ID = "test-project"
        employee_user.person_id = None
        employee_user.firebase_uid = "fb-uid-no-person"
        employee_user.save()

        monkeypatch.setattr(
            "apps.accounts.views._verify_firebase_id_token",
            lambda token: {"sub": "fb-uid-no-person"},
        )
        resp = client.post(
            reverse("google_login"),
            data='{"id_token": "valid-token"}',
            content_type="application/json",
        )
        assert resp.status_code == 403
        assert "_auth_user_id" not in client.session

    def test_google_login_rejects_invalid_token(self, client, settings, monkeypatch):
        settings.FIREBASE_PROJECT_ID = "test-project"

        def _fail(_token):
            raise ValueError("bad token")

        monkeypatch.setattr("apps.accounts.views._verify_firebase_id_token", _fail)
        resp = client.post(
            reverse("google_login"),
            data='{"id_token": "bad-token"}',
            content_type="application/json",
        )
        assert resp.status_code == 401

    def test_google_login_rejects_inactive_synced_user(
        self, client, settings, employee_user, monkeypatch
    ):
        import uuid

        settings.FIREBASE_PROJECT_ID = "test-project"
        employee_user.person_id = uuid.uuid4()
        employee_user.firebase_uid = "fb-uid-inactive"
        employee_user.is_active = False
        employee_user.save()

        monkeypatch.setattr(
            "apps.accounts.views._verify_firebase_id_token",
            lambda token: {"sub": "fb-uid-inactive"},
        )
        resp = client.post(
            reverse("google_login"),
            data='{"id_token": "valid-token"}',
            content_type="application/json",
        )
        assert resp.status_code == 403
        assert "_auth_user_id" not in client.session

    def test_get_synced_people_filters_by_person_id_and_orders_by_person_code(
        self, employee_user, intern_user, admin_user
    ):
        import uuid

        from apps.accounts.identity import get_synced_people

        employee_user.person_id = uuid.uuid4()
        employee_user.person_code = "EMP-002"
        employee_user.full_name = "Rohan Employee"
        employee_user.save()

        intern_user.person_id = uuid.uuid4()
        intern_user.person_code = "EMP-001"
        intern_user.full_name = "Asha Intern"
        intern_user.save()

        admin_user.person_id = None
        admin_user.save()

        people = get_synced_people()
        assert [p["person_code"] for p in people] == ["EMP-001", "EMP-002"]
        assert [p["email"] for p in people] == [intern_user.email, employee_user.email]
