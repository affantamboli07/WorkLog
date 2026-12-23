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
