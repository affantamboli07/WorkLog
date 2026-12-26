import re

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.exceptions import ValidationError
from django.db import models


def generate_temp_password(email: str) -> str:
    """Generate a temporary password in `<user>@1234` format from an email address."""
    local_part = (email or "").split("@")[0].strip().lower()
    cleaned = re.sub(r"[^a-z0-9._-]", "", local_part)
    prefix = cleaned or "user"
    return f"{prefix}@1234"


class UserManager(BaseUserManager):
    """Email-based user manager for WorkLog."""

    use_in_migrations = True

    def _create_user(self, email: str, password: str | None, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email: str, password: str | None = None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        extra_fields.setdefault("role", User.Role.EMPLOYEE)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email: str, password: str | None = None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", User.Role.ADMIN)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        return self._create_user(email, password, **extra_fields)


class User(AbstractUser):
    """Custom user model with email login, roles, intern mentor, and first-login password flag."""

    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Admin"
        EMPLOYEE = "EMPLOYEE", "Employee"
        INTERN = "INTERN", "Intern"

    username = None
    email = models.EmailField("email address", unique=True)
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.EMPLOYEE,
        db_index=True,
    )
    department = models.CharField(max_length=100, blank=True)
    designation = models.CharField(max_length=100, blank=True)
    mentor = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="mentees",
        help_text="Assigned mentor (for interns).",
    )
    must_change_password = models.BooleanField(
        default=False,
        help_text="Require the user to change their password on next login.",
    )
    # Centrally-synced identity fields (managed by Supabase org sync; do not assign directly)
    person_id = models.UUIDField(unique=True, null=True, blank=True)
    person_code = models.TextField(null=True, blank=True)  # noqa: DJ001
    full_name = models.TextField(null=True, blank=True)  # noqa: DJ001
    firebase_uid = models.TextField(unique=True, null=True, blank=True)
    phone = models.TextField(null=True, blank=True)  # noqa: DJ001
    joining_date = models.TextField(null=True, blank=True)  # noqa: DJ001
    ending_date = models.TextField(null=True, blank=True)  # noqa: DJ001

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    class Meta:
        ordering = ["first_name", "last_name", "email"]

    def __str__(self) -> str:
        name = self.get_full_name().strip() or (self.full_name or "").strip()
        return name or self.email

    @property
    def effective_role(self) -> str:
        if self.is_superuser:
            return self.Role.ADMIN
        return self.role

    @property
    def is_admin_role(self) -> bool:
        return self.effective_role == self.Role.ADMIN

    @property
    def is_employee_role(self) -> bool:
        return self.effective_role in (self.Role.EMPLOYEE, self.Role.INTERN)

    @property
    def is_regular_employee(self) -> bool:
        return self.effective_role == self.Role.EMPLOYEE

    @property
    def is_intern(self) -> bool:
        return self.effective_role == self.Role.INTERN

    @property
    def login_id(self) -> str:
        return self.email.split("@")[0]

    def clean(self) -> None:
        super().clean()
        if self.mentor_id and self.pk and self.mentor_id == self.pk:
            raise ValidationError({"mentor": "A user cannot be their own mentor."})
        if self.role != self.Role.INTERN:
            self.mentor = None

    def to_audit_dict(self) -> dict:
        return {
            "email": self.email,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "role": self.role,
            "department": self.department,
            "designation": self.designation,
            "mentor_id": self.mentor_id,
            "is_active": self.is_active,
            "must_change_password": self.must_change_password,
        }
