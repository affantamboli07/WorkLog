import pytest
from django.core.exceptions import ValidationError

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


# Authentication and central account management are covered in test_central_auth.py.
