import pytest
from django.contrib.auth import get_user_model

User = get_user_model()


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
