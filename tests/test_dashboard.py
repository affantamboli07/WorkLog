from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.logs.models import DailyLog


@pytest.mark.django_db
class TestDashboards:
    def test_admin_is_redirected_from_home_to_admin_home(self, client, admin_user):
        client.force_login(admin_user)
        resp = client.get(reverse("home"))
        assert resp.status_code == 302
        assert resp.url == reverse("admin_home")

    def test_employee_cannot_access_admin_home(self, client, employee_user):
        client.force_login(employee_user)
        assert client.get(reverse("admin_home")).status_code == 403

    def test_employee_dashboard_shows_today_and_monthly_stats(self, client, employee_user):
        today = timezone.localdate()
        DailyLog.objects.create(
            employee=employee_user,
            work_date=today,
            title="Built dashboard",
            description="Dashboard work",
            hours_spent=Decimal("6.5"),
            status=DailyLog.Status.SUBMITTED,
        )
        client.force_login(employee_user)
        resp = client.get(reverse("home"))
        assert resp.status_code == 200
        assert b"Built dashboard" in resp.content
        assert b"6.5 h" in resp.content

    def test_intern_dashboard_shows_assigned_mentor(self, client, intern_user, employee_user):
        client.force_login(intern_user)
        resp = client.get(reverse("home"))
        assert resp.status_code == 200
        assert employee_user.email.encode() in resp.content

    def test_admin_dashboard_shows_missing_today_and_pending_approvals(
        self, client, admin_user, employee_user, intern_user
    ):
        today = timezone.localdate()
        pending = DailyLog.objects.create(
            employee=employee_user,
            work_date=today,
            title="Pending submission",
            description="Awaiting approval",
            hours_spent=Decimal("8.0"),
            status=DailyLog.Status.SUBMITTED,
        )
        # intern_user has not logged today
        client.force_login(admin_user)
        resp = client.get(reverse("admin_home"))
        assert resp.status_code == 200
        assert b"Pending submission" in resp.content
        assert intern_user.email.encode() in resp.content

        # One-click approve from admin dashboard redirects back to /manage/
        approve_resp = client.post(
            reverse("admin_log_approve", args=[pending.pk]),
            {"next": reverse("admin_home")},
        )
        assert approve_resp.status_code == 302
        assert approve_resp.url == reverse("admin_home")
        pending.refresh_from_db()
        assert pending.status == DailyLog.Status.APPROVED

    def test_inactive_users_excluded_from_missing_today(self, client, admin_user, other_employee):
        other_employee.is_active = False
        other_employee.save()
        client.force_login(admin_user)
        resp = client.get(reverse("admin_home"))
        assert resp.status_code == 200
        assert other_employee.email.encode() not in resp.content

    def test_older_logs_not_counted_as_today(self, client, admin_user, employee_user):
        yesterday = timezone.localdate() - timedelta(days=1)
        DailyLog.objects.create(
            employee=employee_user,
            work_date=yesterday,
            title="Yesterday task",
            description="Done yesterday",
            hours_spent=Decimal("7.0"),
            status=DailyLog.Status.APPROVED,
        )
        client.force_login(admin_user)
        resp = client.get(reverse("admin_home"))
        assert resp.status_code == 200
        assert employee_user.email.encode() in resp.content
