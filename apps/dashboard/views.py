from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from apps.accounts.decorators import admin_required
from apps.accounts.models import User
from apps.logs.models import AuditLog, DailyLog, TodoItem
from apps.logs.views import attach_todos_to_logs
from apps.projects.models import Project, ProjectPhase


def _time_greeting() -> str:
    hour = timezone.localtime().hour
    if hour < 12:
        return "Good morning"
    if hour < 17:
        return "Good afternoon"
    return "Good evening"


def _dashboard_projects_for(user: User, limit: int = 5) -> list[Project]:
    qs = Project.objects.annotate(
        phase_total=Count("phases", distinct=True),
        phase_completed=Count(
            "phases",
            filter=Q(phases__status=ProjectPhase.Status.COMPLETED),
            distinct=True,
        ),
    )
    if not user.is_admin_role:
        qs = qs.filter(Q(lead=user) | Q(members=user)).distinct()
    projects = list(qs[:limit])
    for proj in projects:
        if proj.status == Project.Status.COMPLETED:
            proj.progress_pct = 100
        elif proj.phase_total:
            proj.progress_pct = int((proj.phase_completed / proj.phase_total) * 100)
        else:
            proj.progress_pct = 0
    return projects


@login_required
def home_view(request: HttpRequest) -> HttpResponse:
    if request.user.is_admin_role:
        return redirect("admin_home")

    today = timezone.localdate()
    month_start = today.replace(day=1)

    user_logs = DailyLog.objects.select_related("employee", "approved_by").filter(
        employee=request.user
    )
    today_log = user_logs.filter(work_date=today).first()

    month_stats = user_logs.filter(
        work_date__gte=month_start, work_date__lte=today
    ).aggregate(
        total_hours=Sum("hours_spent"),
        total_entries=Count("id"),
        approved_entries=Count("id", filter=Q(status=DailyLog.Status.APPROVED)),
        submitted_entries=Count("id", filter=Q(status=DailyLog.Status.SUBMITTED)),
    )
    month_hours = month_stats["total_hours"] or Decimal("0.0")
    month_entries = month_stats["total_entries"] or 0
    month_approved = month_stats["approved_entries"] or 0
    month_submitted = month_stats["submitted_entries"] or 0

    recent_logs = list(user_logs[:5])
    attach_todos_to_logs(recent_logs)

    today_todos = list(
        TodoItem.objects.filter(employee=request.user, work_date=today).order_by(
            "is_completed", "created_at"
        )
    )
    today_todos_total = len(today_todos)
    today_todos_completed = sum(1 for item in today_todos if item.is_completed)

    assigned_interns_count = User.objects.filter(
        mentor=request.user,
        role=User.Role.INTERN,
    ).count()

    return render(
        request,
        "dashboard/employee_home.html",
        {
            "greeting": _time_greeting(),
            "today": today,
            "today_log": today_log,
            "month_hours": month_hours,
            "month_entries": month_entries,
            "month_approved": month_approved,
            "month_submitted": month_submitted,
            "recent_logs": recent_logs,
            "today_todos": today_todos,
            "today_todos_total": today_todos_total,
            "today_todos_completed": today_todos_completed,
            "assigned_interns_count": assigned_interns_count,
            "dashboard_projects": _dashboard_projects_for(request.user),
        },
    )


@admin_required
def admin_home_view(request: HttpRequest) -> HttpResponse:
    today = timezone.localdate()
    month_start = today.replace(day=1)

    active_users_qs = User.objects.filter(is_active=True)
    active_users_count = active_users_qs.count()
    active_workers = list(
        active_users_qs.filter(role__in=[User.Role.EMPLOYEE, User.Role.INTERN]).order_by(
            "first_name", "last_name", "email"
        )
    )

    logged_today_ids = set(
        DailyLog.objects.filter(work_date=today).values_list("employee_id", flat=True)
    )
    missing_today = [u for u in active_workers if u.pk not in logged_today_ids]

    pending_qs = DailyLog.objects.select_related("employee", "approved_by").filter(
        status=DailyLog.Status.SUBMITTED
    )
    pending_count = pending_qs.count()
    pending_logs = list(pending_qs[:10])
    attach_todos_to_logs(pending_logs)

    today_logs_count = len(logged_today_ids)
    month_hours_total = DailyLog.objects.filter(
        work_date__gte=month_start, work_date__lte=today
    ).aggregate(total=Sum("hours_spent"))["total"] or Decimal("0.0")
    recent_activity = list(AuditLog.objects.select_related("actor")[:10])
    assigned_interns_count = User.objects.filter(
        mentor=request.user,
        role=User.Role.INTERN,
    ).count()

    return render(
        request,
        "dashboard/admin_home.html",
        {
            "today": today,
            "active_users_count": active_users_count,
            "pending_count": pending_count,
            "today_logs_count": today_logs_count,
            "month_hours_total": month_hours_total,
            "missing_today": missing_today,
            "pending_logs": pending_logs,
            "recent_activity": recent_activity,
            "assigned_interns_count": assigned_interns_count,
            "dashboard_projects": _dashboard_projects_for(request.user),
        },
    )
