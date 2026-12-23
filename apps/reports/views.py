import csv
from datetime import date
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils import timezone

from apps.accounts.decorators import admin_required
from apps.accounts.models import User
from apps.logs.models import DailyLog


def _resolve_date_range(request: HttpRequest) -> tuple[date, date]:
    today = timezone.localdate()
    default_from = today.replace(day=1)

    raw_from = request.GET.get("date_from", "").strip()
    raw_to = request.GET.get("date_to", "").strip()

    try:
        date_from = date.fromisoformat(raw_from) if raw_from else default_from
    except ValueError:
        date_from = default_from

    try:
        date_to = date.fromisoformat(raw_to) if raw_to else today
    except ValueError:
        date_to = today

    if date_from > date_to:
        date_from, date_to = date_to, date_from

    return date_from, date_to


def _build_report_rows(date_from: date, date_to: date) -> tuple[list[dict], dict]:
    date_filter = Q(
        daily_logs__work_date__gte=date_from,
        daily_logs__work_date__lte=date_to,
    )

    users = (
        User.objects.filter(role__in=[User.Role.EMPLOYEE, User.Role.INTERN])
        .annotate(
            total_entries=Count("daily_logs", filter=date_filter),
            draft_count=Count(
                "daily_logs",
                filter=date_filter & Q(daily_logs__status=DailyLog.Status.DRAFT),
            ),
            submitted_count=Count(
                "daily_logs",
                filter=date_filter & Q(daily_logs__status=DailyLog.Status.SUBMITTED),
            ),
            approved_count=Count(
                "daily_logs",
                filter=date_filter & Q(daily_logs__status=DailyLog.Status.APPROVED),
            ),
            total_hours=Sum("daily_logs__hours_spent", filter=date_filter),
            approved_hours=Sum(
                "daily_logs__hours_spent",
                filter=date_filter & Q(daily_logs__status=DailyLog.Status.APPROVED),
            ),
        )
        .order_by("first_name", "last_name", "email")
    )

    rows = []
    totals = {
        "entries": 0,
        "draft": 0,
        "submitted": 0,
        "approved": 0,
        "total_hours": Decimal("0.0"),
        "approved_hours": Decimal("0.0"),
    }

    for user in users:
        total_hours = user.total_hours or Decimal("0.0")
        approved_hours = user.approved_hours or Decimal("0.0")
        row = {
            "user": user,
            "total_entries": user.total_entries,
            "draft_count": user.draft_count,
            "submitted_count": user.submitted_count,
            "approved_count": user.approved_count,
            "total_hours": total_hours,
            "approved_hours": approved_hours,
        }
        rows.append(row)

        totals["entries"] += user.total_entries
        totals["draft"] += user.draft_count
        totals["submitted"] += user.submitted_count
        totals["approved"] += user.approved_count
        totals["total_hours"] += total_hours
        totals["approved_hours"] += approved_hours

    return rows, totals


@admin_required
def report_view(request: HttpRequest) -> HttpResponse:
    date_from, date_to = _resolve_date_range(request)
    rows, totals = _build_report_rows(date_from, date_to)

    return render(
        request,
        "reports/report_list.html",
        {
            "date_from": date_from,
            "date_to": date_to,
            "rows": rows,
            "totals": totals,
        },
    )


@admin_required
def report_export_view(request: HttpRequest) -> HttpResponse:
    date_from, date_to = _resolve_date_range(request)
    rows, _ = _build_report_rows(date_from, date_to)

    filename = f"worklog-report-{date_from.isoformat()}-to-{date_to.isoformat()}.csv"
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    # UTF-8 BOM for Excel compatibility
    response.write("\ufeff")

    writer = csv.writer(response)
    writer.writerow(
        [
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
    )

    for row in rows:
        user = row["user"]
        writer.writerow(
            [
                str(user),
                user.email,
                user.get_role_display(),
                user.department,
                user.designation,
                row["total_entries"],
                row["draft_count"],
                row["submitted_count"],
                row["approved_count"],
                f"{row['total_hours']:.1f}",
                f"{row['approved_hours']:.1f}",
            ]
        )

    return response
