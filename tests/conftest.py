import uuid

import pytest
from django.contrib.auth import get_user_model
from django.test import Client

User = get_user_model()


@pytest.fixture(autouse=True)
def verified_test_sessions(monkeypatch):
    """force_login simulates an already verified session in unrelated view tests."""
    original = Client.force_login

    def force_login(client, user, backend=None):
        if user.person_id is None:
            user.person_id = uuid.uuid4()
        if not user.firebase_uid:
            user.firebase_uid = f"test-uid-{user.pk}"
        user.save(update_fields=["person_id", "firebase_uid"])
        original(client, user, backend=backend)
        session = client.session
        session["firebase_uid"] = user.firebase_uid
        session["person_id"] = str(user.person_id)
        session["firebase_email"] = user.email.lower()
        session["firebase_auth_time"] = 1700000000
        session.save()

    monkeypatch.setattr(Client, "force_login", force_login)
    monkeypatch.setattr("apps.accounts.middleware.firebase_session_valid", lambda *args: True)


@pytest.fixture
def password() -> str:
    return "WorkLogPass123!"


@pytest.fixture
def admin_user(db, password):
    return User.objects.create_user(
        email="admin@company.com",
        password=password,
        first_name="Asha",
        last_name="Admin",
        role=User.Role.ADMIN,
        department="Operations",
        designation="Engineering Manager",
    )


@pytest.fixture
def superuser(db, password):
    return User.objects.create_superuser(
        email="super@company.com",
        password=password,
        first_name="Super",
        last_name="User",
    )


@pytest.fixture
def employee_user(db, password):
    return User.objects.create_user(
        email="emp@company.com",
        password=password,
        first_name="Rohan",
        last_name="Dev",
        role=User.Role.EMPLOYEE,
        department="Engineering",
        designation="Backend Engineer",
    )


@pytest.fixture
def other_employee(db, password):
    return User.objects.create_user(
        email="emp2@company.com",
        password=password,
        first_name="Meera",
        last_name="QA",
        role=User.Role.EMPLOYEE,
        department="Quality",
        designation="QA Engineer",
    )


@pytest.fixture
def intern_user(db, password, employee_user):
    return User.objects.create_user(
        email="intern@company.com",
        password=password,
        first_name="Kabir",
        last_name="Intern",
        role=User.Role.INTERN,
        department="Engineering",
        designation="Software Intern",
        mentor=employee_user,
    )
