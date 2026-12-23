from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.admin.sites import AdminSite
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.logs.admin import AuditLogAdmin
from apps.logs.models import AuditLog, DailyLog


@pytest.mark.django_db
class TestDailyLogModel:
    def test_unique_per_employee_per_day(self, employee_user):
        today = timezone.localdate()
        DailyLog.objects.create(
            employee=employee_user,
            work_date=today,
            title="Day 1",
            description="Built feature",
            hours_spent=Decimal("8.0"),
        )
        with pytest.raises(IntegrityError):
            DailyLog.objects.create(
                employee=employee_user,
                work_date=today,
                title="Duplicate",
                description="Duplicate entry",
                hours_spent=Decimal("2.0"),
            )

    def test_future_date_rejected(self, employee_user):
        tomorrow = timezone.localdate() + timedelta(days=1)
        log = DailyLog(
            employee=employee_user,
            work_date=tomorrow,
            title="Future work",
            description="Not allowed",
            hours_spent=Decimal("4.0"),
        )
        with pytest.raises(ValidationError):
            log.full_clean()

    @pytest.mark.parametrize("bad_hours", [Decimal("0.0"), Decimal("0.4"), Decimal("24.5")])
    def test_hours_bounds_enforced(self, employee_user, bad_hours):
        log = DailyLog(
            employee=employee_user,
            work_date=timezone.localdate(),
            title="Hours test",
            description="Testing bounds",
            hours_spent=bad_hours,
        )
        with pytest.raises(ValidationError):
            log.full_clean()


@pytest.mark.django_db
class TestEmployeeLogWorkflow:
    def test_admin_cannot_access_employee_log_views(self, client, admin_user):
        client.force_login(admin_user)
        assert client.get(reverse("my_logs")).status_code == 403
        assert client.get(reverse("log_create")).status_code == 403

    def test_employee_can_create_draft_and_submit(self, client, employee_user):
        client.force_login(employee_user)
        today = timezone.localdate()

        resp = client.post(
            reverse("log_create"),
            {
                "work_date": today.isoformat(),
                "title": "API endpoints",
                "description": "Implemented auth views",
                "hours_spent": "7.5",
                "submit_action": "draft",
            },
        )
        assert resp.status_code == 302
        log = DailyLog.objects.get(employee=employee_user, work_date=today)
        assert log.status == DailyLog.Status.DRAFT
        assert AuditLog.objects.filter(
            action="log_created", entity="DailyLog", entity_id=log.pk
        ).exists()

        # Submit the draft
        resp = client.post(
            reverse("log_edit", args=[log.pk]),
            {
                "work_date": today.isoformat(),
                "title": "API endpoints + tests",
                "description": "Implemented auth views and unit tests",
                "hours_spent": "8.0",
                "submit_action": "submit",
            },
        )
        assert resp.status_code == 302
        log.refresh_from_db()
        assert log.status == DailyLog.Status.SUBMITTED
        assert log.hours_spent == Decimal("8.0")

        # Withdraw back to draft
        resp = client.post(
            reverse("log_edit", args=[log.pk]),
            {
                "work_date": today.isoformat(),
                "title": "API endpoints + tests",
                "description": "Need to add one more note",
                "hours_spent": "8.0",
                "submit_action": "draft",
            },
        )
        assert resp.status_code == 302
        log.refresh_from_db()
        assert log.status == DailyLog.Status.DRAFT
        assert AuditLog.objects.filter(
            action="log_updated", entity="DailyLog", entity_id=log.pk
        ).count() == 2

    def test_duplicate_day_rejected_in_form(self, client, employee_user):
        today = timezone.localdate()
        DailyLog.objects.create(
            employee=employee_user,
            work_date=today,
            title="Existing",
            description="Already logged",
            hours_spent=Decimal("6.0"),
        )
        client.force_login(employee_user)
        resp = client.post(
            reverse("log_create"),
            {
                "work_date": today.isoformat(),
                "title": "Second entry",
                "description": "Should fail",
                "hours_spent": "2.0",
                "submit_action": "draft",
            },
        )
        assert resp.status_code == 200
        assert DailyLog.objects.filter(employee=employee_user, work_date=today).count() == 1

    def test_other_users_log_returns_404(self, client, employee_user, other_employee):
        other_log = DailyLog.objects.create(
            employee=other_employee,
            work_date=timezone.localdate(),
            title="QA Run",
            description="Regression suite",
            hours_spent=Decimal("5.0"),
        )
        client.force_login(employee_user)
        assert client.get(reverse("log_edit", args=[other_log.pk])).status_code == 404
        assert client.post(reverse("log_delete", args=[other_log.pk])).status_code == 404

    def test_approved_log_is_locked(self, client, employee_user, admin_user):
        log = DailyLog.objects.create(
            employee=employee_user,
            work_date=timezone.localdate(),
            title="Locked entry",
            description="Already approved",
            hours_spent=Decimal("8.0"),
            status=DailyLog.Status.APPROVED,
            approved_by=admin_user,
            approved_at=timezone.now(),
        )
        client.force_login(employee_user)
        assert client.get(reverse("log_edit", args=[log.pk])).status_code == 403
        assert client.post(reverse("log_delete", args=[log.pk])).status_code == 403

    def test_employee_can_delete_own_draft(self, client, employee_user):
        log = DailyLog.objects.create(
            employee=employee_user,
            work_date=timezone.localdate(),
            title="Temp draft",
            description="Will delete",
            hours_spent=Decimal("2.0"),
            status=DailyLog.Status.DRAFT,
        )
        client.force_login(employee_user)
        resp = client.post(reverse("log_delete", args=[log.pk]))
        assert resp.status_code == 302
        assert not DailyLog.objects.filter(pk=log.pk).exists()
        assert AuditLog.objects.filter(
            action="log_deleted", entity="DailyLog", entity_id=log.pk
        ).exists()

    def test_my_logs_status_filter(self, client, employee_user):
        today = timezone.localdate()
        DailyLog.objects.create(
            employee=employee_user,
            work_date=today,
            title="Draft Work",
            description="Draft desc",
            hours_spent=Decimal("4.0"),
            status=DailyLog.Status.DRAFT,
        )
        DailyLog.objects.create(
            employee=employee_user,
            work_date=today - timedelta(days=1),
            title="Submitted Work",
            description="Submitted desc",
            hours_spent=Decimal("7.0"),
            status=DailyLog.Status.SUBMITTED,
        )
        client.force_login(employee_user)
        resp = client.get(reverse("my_logs"), {"status": "SUBMITTED"})
        assert resp.status_code == 200
        assert b"Submitted Work" in resp.content
        assert b"Draft Work" not in resp.content


@pytest.mark.django_db
class TestAdminLogReviewAndAudit:
    def test_employee_gets_403_on_admin_logs(self, client, employee_user):
        client.force_login(employee_user)
        assert client.get(reverse("admin_log_list")).status_code == 403

    def test_admin_can_filter_logs(self, client, admin_user, employee_user, intern_user):
        today = timezone.localdate()
        DailyLog.objects.create(
            employee=employee_user,
            work_date=today,
            title="Backend refactor",
            description="Cleaned queries",
            hours_spent=Decimal("6.0"),
            status=DailyLog.Status.SUBMITTED,
        )
        DailyLog.objects.create(
            employee=intern_user,
            work_date=today - timedelta(days=2),
            title="UI polish",
            description="Fixed CSS",
            hours_spent=Decimal("5.0"),
            status=DailyLog.Status.DRAFT,
        )
        client.force_login(admin_user)
        resp = client.get(
            reverse("admin_log_list"),
            {"employee": str(employee_user.pk), "status": "SUBMITTED", "q": "refactor"},
        )
        assert resp.status_code == 200
        assert b"Backend refactor" in resp.content
        assert b"UI polish" not in resp.content

    def test_only_submitted_log_can_be_approved(self, client, admin_user, employee_user):
        today = timezone.localdate()
        draft_log = DailyLog.objects.create(
            employee=employee_user,
            work_date=today - timedelta(days=1),
            title="Still Draft",
            description="Not submitted",
            hours_spent=Decimal("3.0"),
            status=DailyLog.Status.DRAFT,
        )
        submitted_log = DailyLog.objects.create(
            employee=employee_user,
            work_date=today,
            title="Ready to Approve",
            description="Done",
            hours_spent=Decimal("8.0"),
            status=DailyLog.Status.SUBMITTED,
        )

        client.force_login(admin_user)

        # GET not allowed
        assert client.get(reverse("admin_log_approve", args=[submitted_log.pk])).status_code == 405

        # Draft cannot be approved
        client.post(reverse("admin_log_approve", args=[draft_log.pk]))
        draft_log.refresh_from_db()
        assert draft_log.status == DailyLog.Status.DRAFT

        # Submitted can be approved
        client.post(reverse("admin_log_approve", args=[submitted_log.pk]))
        submitted_log.refresh_from_db()
        assert submitted_log.status == DailyLog.Status.APPROVED
        assert submitted_log.approved_by == admin_user
        assert submitted_log.approved_at is not None

        audit = AuditLog.objects.get(
            action="log_approved", entity="DailyLog", entity_id=submitted_log.pk
        )
        assert audit.actor == admin_user
        assert audit.before["status"] == DailyLog.Status.SUBMITTED
        assert audit.after["status"] == DailyLog.Status.APPROVED

    def test_account_actions_write_audit_logs(self, client, admin_user, employee_user):
        client.force_login(admin_user)

        # Create user
        client.post(
            reverse("user_create"),
            {
                "email": "audited@company.com",
                "first_name": "Audit",
                "last_name": "Target",
                "role": User.Role.EMPLOYEE,
                "department": "Engineering",
                "designation": "Engineer",
                "password": "StrongPassword123!",
                "is_active": "on",
            },
        )
        created = User.objects.get(email="audited@company.com")
        assert AuditLog.objects.filter(
            action="user_created", entity="User", entity_id=created.pk
        ).exists()

        # Deactivate & reactivate
        client.post(reverse("user_toggle_active", args=[created.pk]))
        assert AuditLog.objects.filter(
            action="user_deactivated", entity="User", entity_id=created.pk
        ).exists()

        client.post(reverse("user_toggle_active", args=[created.pk]))
        assert AuditLog.objects.filter(
            action="user_activated", entity="User", entity_id=created.pk
        ).exists()

        # Profile update
        client.force_login(employee_user)
        client.post(
            reverse("profile"),
            {
                "first_name": "Rohan",
                "last_name": "Updated",
                "department": "Core",
                "designation": "Lead",
            },
        )
        assert AuditLog.objects.filter(
            action="profile_updated", entity="User", entity_id=employee_user.pk
        ).exists()

    def test_audit_log_admin_is_read_only(self, superuser, rf):
        req = rf.get("/django-admin/logs/auditlog/")
        req.user = superuser
        model_admin = AuditLogAdmin(AuditLog, AdminSite())
        assert model_admin.has_add_permission(req) is False
        assert model_admin.has_change_permission(req) is False
        assert model_admin.has_delete_permission(req) is False
