from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


class DailyLog(models.Model):
    """A single day's work log submitted by an employee or intern."""

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SUBMITTED = "SUBMITTED", "Submitted"
        APPROVED = "APPROVED", "Approved"

    employee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="daily_logs",
    )
    work_date = models.DateField(db_index=True)
    title = models.CharField(max_length=200)
    description = models.TextField()
    blocker = models.TextField(
        blank=True,
        default="",
        help_text="Optional errors, issues, or blockers faced during work.",
    )
    hours_spent = models.DecimalField(
        max_digits=4,
        decimal_places=1,
        validators=[
            MinValueValidator(Decimal("0.5")),
            MaxValueValidator(Decimal("24.0")),
        ],
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_logs",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-work_date", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["employee", "work_date"],
                name="unique_employee_work_date",
            )
        ]

    def __str__(self) -> str:
        return f"{self.employee} — {self.work_date} ({self.status})"

    @property
    def is_editable(self) -> bool:
        return self.status != self.Status.APPROVED

    @property
    def can_approve(self) -> bool:
        return self.status == self.Status.SUBMITTED

    def clean(self) -> None:
        super().clean()
        if self.work_date and self.work_date > timezone.localdate():
            raise ValidationError({"work_date": "Work date cannot be in the future."})

    def to_audit_dict(self) -> dict:
        return {
            "employee_id": self.employee_id,
            "work_date": self.work_date.isoformat() if self.work_date else None,
            "title": self.title,
            "description": self.description,
            "blocker": self.blocker,
            "hours_spent": str(self.hours_spent),
            "status": self.status,
            "approved_by_id": self.approved_by_id,
            "approved_at": self.approved_at.isoformat() if self.approved_at else None,
        }


class TodoItem(models.Model):
    """Per-day checklist task for an employee or intern."""

    employee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="todo_items",
    )
    work_date = models.DateField(default=timezone.localdate, db_index=True)
    title = models.CharField(max_length=255)
    is_completed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-work_date", "is_completed", "created_at"]

    def __str__(self) -> str:
        mark = "x" if self.is_completed else " "
        return f"[{mark}] {self.title} ({self.employee}, {self.work_date})"


class AuditLog(models.Model):
    """Immutable audit trail for log and user lifecycle actions."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_actions",
    )
    action = models.CharField(max_length=50, db_index=True)
    entity = models.CharField(max_length=50, db_index=True)
    entity_id = models.PositiveBigIntegerField(null=True, blank=True, db_index=True)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-timestamp"]

    def __str__(self) -> str:
        actor_label = self.actor.email if self.actor else "system"
        return f"[{self.timestamp:%Y-%m-%d %H:%M}] {actor_label}: {self.action} ({self.entity} #{self.entity_id})"
