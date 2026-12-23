import csv
import io
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.logs.models import DailyLog


@pytest.mark.django_db
class TestReports:
    def test_employee_gets_403_on_reports_and_export(self, client, employee_user):
        client.force_login(employee_user)
        assert client.get(reverse("reports")).status_code == 403
        assert client.get(reverse("report_export")).status_code == 403

    def test_report_aggregates_per_employee_for_date_range(
        self, client, admin_user, employee_user, intern_user
    ):
        today = timezone.localdate()
        in_range = today - timedelta(days=1)
        out_of_range = today - timedelta(days=40)

        DailyLog.objects.create(
            employee=employee_user,
            work_date=today,
            title="Today work",
            description="Approved entry",
            hours_spent=Decimal("8.0"),
            status=DailyLog.Status.APPROVED,
        )
        DailyLog.objects.create(
            employee=employee_user,
            work_date=in_range,
            title="Yesterday work",
            description="Submitted entry",
            hours_spent=Decimal("4.5"),
            status=DailyLog.Status.SUBMITTED,
        )
        DailyLog.objects.create(
            employee=employee_user,
            work_date=out_of_range,
            title="Old work",
            description="Outside range",
            hours_spent=Decimal("9.0"),
            status=DailyLog.Status.APPROVED,
        )
        DailyLog.objects.create(
            employee=intern_user,
            work_date=today,
            title="Intern work",
            description="Draft entry",
            hours_spent=Decimal("5.0"),
            status=DailyLog.Status.DRAFT,
        )

        client.force_login(admin_user)
        resp = client.get(
            reverse("reports"),
            {
                "date_from": (today - timedelta(days=5)).isoformat(),
                "date_to": today.isoformat(),
            },
        )
        assert resp.status_code == 200
        rows_by_email = {r["user"].email: r for r in resp.context["rows"]}

        emp_row = rows_by_email[employee_user.email]
        assert emp_row["total_entries"] == 2
        assert emp_row["approved_count"] == 1
        assert emp_row["submitted_count"] == 1
        assert emp_row["total_hours"] == Decimal("12.5")
        assert emp_row["approved_hours"] == Decimal("8.0")

        intern_row = rows_by_email[intern_user.email]
        assert intern_row["total_entries"] == 1
        assert intern_row["draft_count"] == 1
        assert intern_row["total_hours"] == Decimal("5.0")
        assert intern_row["approved_hours"] == Decimal("0.0")

    def test_csv_export_has_utf8_bom_and_expected_rows(
        self, client, admin_user, employee_user
    ):
        today = timezone.localdate()
        DailyLog.objects.create(
            employee=employee_user,
            work_date=today,
            title="Exported work",
            description="CSV check",
            hours_spent=Decimal("7.5"),
            status=DailyLog.Status.APPROVED,
        )

        client.force_login(admin_user)
        resp = client.get(
            reverse("report_export"),
            {"date_from": today.isoformat(), "date_to": today.isoformat()},
        )
        assert resp.status_code == 200
        assert "text/csv" in resp["Content-Type"]
        assert "attachment; filename=" in resp["Content-Disposition"]

        raw = resp.content.decode("utf-8")
        assert raw.startswith("\ufeff")

        reader = list(csv.reader(io.StringIO(raw.lstrip("\ufeff"))))
        assert reader[0] == [
            "Employee",
            "Email",
            "Role",
            "Department",
            "Designation",
            "Entries",
            "Draft",
            "Submitted",
            "Approved",
            "Total Hours",
            "Approved Hours",
        ]
        emp_csv_row = next(r for r in reader[1:] if r[1] == employee_user.email)
        assert emp_csv_row[5] == "1"
        assert emp_csv_row[8] == "1"
        assert emp_csv_row[9] == "7.5"
        assert emp_csv_row[10] == "7.5"

    def test_inverted_date_range_is_normalized(self, client, admin_user):
        today = timezone.localdate()
        earlier = today - timedelta(days=7)
        client.force_login(admin_user)
        resp = client.get(
            reverse("reports"),
            {"date_from": today.isoformat(), "date_to": earlier.isoformat()},
        )
        assert resp.status_code == 200
        assert resp.context["date_from"] == earlier
        assert resp.context["date_to"] == today
