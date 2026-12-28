import json
from collections import defaultdict
from datetime import date, datetime, time, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.accounts.decorators import admin_required, employee_required, role_required
from apps.accounts.models import User
from apps.projects.models import PhaseSubTask, PhaseTask, Project, ProjectPhase

from .audit import record_audit
from .forms import DailyLogForm, TodoItemForm
from .models import DailyLog, TodoItem


def _parse_iso_date(value: str) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def attach_todos_to_logs(logs) -> None:
    """Attach per-day todo checklists and JSON payloads to a sequence of DailyLog objects."""
    log_list = list(logs)
    if not log_list:
        return

    emp_ids = {log.employee_id for log in log_list}
    dates = {log.work_date for log in log_list}

    todos_by_key: dict[tuple[int, date], list[dict]] = defaultdict(list)
    for item in TodoItem.objects.filter(employee_id__in=emp_ids, work_date__in=dates).order_by(
        "is_completed", "created_at"
    ):
        todos_by_key[(item.employee_id, item.work_date)].append(
            {"title": item.title, "completed": item.is_completed}
        )

    for log in log_list:
        items = todos_by_key.get((log.employee_id, log.work_date), [])
        completed = sum(1 for t in items if t["completed"])
        log.todo_items_list = items
        log.todo_completed_count = completed
        log.todo_total_count = len(items)
        log.detail_json = json.dumps(
            {
                "employee": str(log.employee),
                "email": log.employee.email,
                "role": log.employee.get_role_display(),
                "work_date": log.work_date.strftime("%b %d, %Y"),
                "hours_spent": f"{log.hours_spent} h",
                "status": log.get_status_display(),
                "title": log.title,
                "description": log.description,
                "blocker": log.blocker or "",
                "approved_by": str(log.approved_by) if log.approved_by else "",
                "todos": items,
                "todo_completed": completed,
                "todo_total": len(items),
            }
        )


@employee_required
def my_logs_view(request: HttpRequest) -> HttpResponse:
    base_qs = DailyLog.objects.select_related("employee", "approved_by").filter(
        employee=request.user
    )

    status_counts = {
        row["status"]: row["total"]
        for row in base_qs.values("status").annotate(total=Count("id"))
    }
    total_count = sum(status_counts.values())

    status_filter = request.GET.get("status", "").strip().upper()
    qs = base_qs
    if status_filter in DailyLog.Status.values:
        qs = qs.filter(status=status_filter)
    else:
        status_filter = ""

    paginator = Paginator(qs, 15)
    page_obj = paginator.get_page(request.GET.get("page"))
    attach_todos_to_logs(page_obj.object_list)

    return render(
        request,
        "logs/my_logs.html",
        {
            "page_obj": page_obj,
            "status_filter": status_filter,
            "counts": {
                "all": total_count,
                "DRAFT": status_counts.get(DailyLog.Status.DRAFT, 0),
                "SUBMITTED": status_counts.get(DailyLog.Status.SUBMITTED, 0),
                "APPROVED": status_counts.get(DailyLog.Status.APPROVED, 0),
            },
        },
    )


def build_daily_todo_summary(user: User, target_date: date) -> dict:
    """Summarize all project tasks/subtasks and daily checklist items completed by user on target_date."""
    tz = timezone.get_current_timezone()
    day_start = timezone.make_aware(datetime.combine(target_date, time.min), tz)
    day_end = day_start + timedelta(days=1)

    completed_tasks = list(
        PhaseTask.objects.select_related("phase__project")
        .filter(
            is_completed=True,
            completed_by=user,
            completed_at__gte=day_start,
            completed_at__lt=day_end,
        )
        .order_by("phase__project__name", "phase__order", "order", "id")
    )
    completed_subtasks = list(
        PhaseSubTask.objects.select_related("task__phase__project")
        .filter(
            is_completed=True,
            completed_by=user,
            completed_at__gte=day_start,
            completed_at__lt=day_end,
        )
        .order_by("task__phase__project__name", "task__phase__order", "task__order", "order", "id")
    )
    completed_daily = list(
        TodoItem.objects.filter(
            employee=user,
            work_date=target_date,
            is_completed=True,
        ).order_by("created_at")
    )

    # Group project work by (project_name, phase_name) -> task -> subtasks
    grouped: dict[tuple[str, str], dict[int, dict]] = defaultdict(dict)
    project_names: list[str] = []
    for task in completed_tasks:
        proj_name = task.phase.project.name
        if proj_name not in project_names:
            project_names.append(proj_name)
        key = (proj_name, task.phase.name)
        grouped[key][task.pk] = {"task": task, "completed": True, "subtasks": []}

    for sub in completed_subtasks:
        task = sub.task
        proj_name = task.phase.project.name
        if proj_name not in project_names:
            project_names.append(proj_name)
        key = (proj_name, task.phase.name)
        if task.pk not in grouped[key]:
            grouped[key][task.pk] = {"task": task, "completed": False, "subtasks": []}
        grouped[key][task.pk]["subtasks"].append(sub)

    sections: list[str] = []
    if grouped:
        proj_lines = ["Project Tasks & Subtasks Completed:"]
        for (proj_name, phase_name), task_map in grouped.items():
            proj_lines.append(f"• {proj_name} — {phase_name}:")
            for entry in task_map.values():
                mark = "[x]" if entry["completed"] else "[-]"
                proj_lines.append(f"  - {mark} {entry['task'].title}")
                for sub in entry["subtasks"]:
                    proj_lines.append(f"      • [x] {sub.title}")
        sections.append("\n".join(proj_lines))

    if completed_daily:
        daily_lines = ["Daily Checklist Completed:"]
        for item in completed_daily:
            daily_lines.append(f"- [x] {item.title}")
        sections.append("\n".join(daily_lines))

    total_count = len(completed_tasks) + len(completed_subtasks) + len(completed_daily)
    if not total_count:
        return {"title": "", "description": "", "count": 0}

    parts: list[str] = []
    if completed_tasks:
        n = len(completed_tasks)
        parts.append(f"{n} task{'s' if n != 1 else ''}")
    if completed_subtasks:
        n = len(completed_subtasks)
        parts.append(f"{n} subtask{'s' if n != 1 else ''}")
    if completed_daily:
        n = len(completed_daily)
        parts.append(f"{n} checklist item{'s' if n != 1 else ''}")
    counts_str = ", ".join(parts)

    if project_names:
        proj_str = ", ".join(project_names[:2])
        if len(project_names) > 2:
            proj_str += f" +{len(project_names) - 2} more"
        auto_title = f"Worked on {proj_str} ({counts_str})"[:200]
    else:
        auto_title = f"Completed {counts_str}"[:200]

    return {
        "title": auto_title,
        "description": "\n\n".join(sections),
        "count": total_count,
    }


@employee_required
def log_create_view(request: HttpRequest) -> HttpResponse:
    selected_date = _parse_iso_date(request.GET.get("date", "").strip()) or timezone.localdate()
    if selected_date > timezone.localdate():
        selected_date = timezone.localdate()

    auto_summary = build_daily_todo_summary(request.user, selected_date)

    if request.method == "POST":
        form = DailyLogForm(request.POST, employee=request.user)
        if form.is_valid():
            log = form.save(commit=False)
            log.employee = request.user
            action = request.POST.get("submit_action", "draft")
            log.status = (
                DailyLog.Status.SUBMITTED
                if action == "submit"
                else DailyLog.Status.DRAFT
            )
            log.save()
            record_audit(
                actor=request.user,
                action="log_created",
                entity="DailyLog",
                entity_id=log.pk,
                before=None,
                after=log.to_audit_dict(),
            )
            if log.status == DailyLog.Status.SUBMITTED:
                messages.success(request, "Work log submitted for approval.")
            else:
                messages.success(request, "Work log saved as draft.")
            return redirect("my_logs")
    else:
        initial = {"work_date": selected_date}
        if auto_summary["count"] > 0:
            initial["title"] = auto_summary["title"]
            initial["description"] = auto_summary["description"]
        form = DailyLogForm(initial=initial, employee=request.user)

    return render(
        request,
        "logs/log_form.html",
        {
            "form": form,
            "is_create": True,
            "auto_summary_count": auto_summary["count"],
            "selected_date": selected_date,
        },
    )


@employee_required
def log_edit_view(request: HttpRequest, pk: int) -> HttpResponse:
    log = get_object_or_404(DailyLog, pk=pk, employee=request.user)
    if not log.is_editable:
        raise PermissionDenied("Approved work logs are locked and cannot be edited.")

    if request.method == "POST":
        before_snapshot = log.to_audit_dict()
        form = DailyLogForm(request.POST, instance=log, employee=request.user)
        if form.is_valid():
            updated_log = form.save(commit=False)
            action = request.POST.get("submit_action")
            if action == "submit":
                updated_log.status = DailyLog.Status.SUBMITTED
            elif action == "draft":
                updated_log.status = DailyLog.Status.DRAFT
            updated_log.save()
            record_audit(
                actor=request.user,
                action="log_updated",
                entity="DailyLog",
                entity_id=updated_log.pk,
                before=before_snapshot,
                after=updated_log.to_audit_dict(),
            )
            if action == "draft" and before_snapshot["status"] == DailyLog.Status.SUBMITTED:
                messages.success(request, "Work log withdrawn back to draft.")
            elif updated_log.status == DailyLog.Status.SUBMITTED:
                messages.success(request, "Work log updated and submitted for approval.")
            else:
                messages.success(request, "Draft work log updated.")
            return redirect("my_logs")
    else:
        form = DailyLogForm(instance=log, employee=request.user)

    return render(
        request,
        "logs/log_form.html",
        {"form": form, "log": log, "is_create": False},
    )


@employee_required
@require_POST
def log_delete_view(request: HttpRequest, pk: int) -> HttpResponse:
    log = get_object_or_404(DailyLog, pk=pk, employee=request.user)
    if not log.is_editable:
        raise PermissionDenied("Approved work logs cannot be deleted.")

    before_snapshot = log.to_audit_dict()
    log_id = log.pk
    log.delete()

    record_audit(
        actor=request.user,
        action="log_deleted",
        entity="DailyLog",
        entity_id=log_id,
        before=before_snapshot,
        after=None,
    )
    messages.success(request, "Work log entry deleted.")
    return redirect("my_logs")


@login_required
def my_todos_view(request: HttpRequest) -> HttpResponse:
    selected_date = _parse_iso_date(request.GET.get("date", "").strip()) or timezone.localdate()

    if request.method == "POST":
        post_date = _parse_iso_date(request.POST.get("work_date", "").strip()) or selected_date
        form = TodoItemForm(request.POST)
        if form.is_valid():
            todo = form.save(commit=False)
            todo.employee = request.user
            todo.work_date = post_date
            todo.save()
            messages.success(request, "Task added to your to-do list.")
            return redirect(f"{request.path}?date={post_date.isoformat()}")
    else:
        form = TodoItemForm()

    todos = TodoItem.objects.filter(employee=request.user, work_date=selected_date).order_by(
        "is_completed", "created_at"
    )
    total_count = todos.count()
    completed_count = todos.filter(is_completed=True).count()
    pct = int((completed_count / total_count) * 100) if total_count else 0

    project_qs = (
        Project.objects.select_related("lead")
        .prefetch_related("phases")
        .annotate(
            phase_total=Count("phases", distinct=True),
            phase_completed=Count(
                "phases",
                filter=Q(phases__status=ProjectPhase.Status.COMPLETED),
                distinct=True,
            ),
            phase_in_progress=Count(
                "phases",
                filter=Q(phases__status=ProjectPhase.Status.IN_PROGRESS),
                distinct=True,
            ),
            phase_not_started=Count(
                "phases",
                filter=Q(phases__status=ProjectPhase.Status.NOT_STARTED),
                distinct=True,
            ),
        )
    )
    if request.user.is_admin_role:
        assigned_projects = list(project_qs.distinct())
    else:
        assigned_projects = list(
            project_qs.filter(Q(lead=request.user) | Q(members=request.user)).distinct()
        )

    for proj in assigned_projects:
        if proj.status == Project.Status.COMPLETED:
            proj.progress_pct = 100
        elif proj.phase_total:
            proj.progress_pct = int((proj.phase_completed / proj.phase_total) * 100)
        else:
            proj.progress_pct = 0

    return render(
        request,
        "logs/my_todos.html",
        {
            "form": form,
            "todos": todos,
            "selected_date": selected_date,
            "total_count": total_count,
            "completed_count": completed_count,
            "progress_pct": pct,
            "assigned_projects": assigned_projects,
        },
    )


def _wants_json(request: HttpRequest) -> bool:
    return (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or "application/json" in request.headers.get("Accept", "")
    )


@login_required
@require_POST
def todo_toggle_view(request: HttpRequest, pk: int) -> HttpResponse:
    todo = get_object_or_404(TodoItem, pk=pk, employee=request.user)
    todo.is_completed = not todo.is_completed
    todo.save(update_fields=["is_completed", "updated_at"])

    if _wants_json(request):
        return JsonResponse({"ok": True, "todo_id": todo.pk, "is_completed": todo.is_completed})

    next_url = request.POST.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return redirect(next_url)
    return redirect(f"/todos/?date={todo.work_date.isoformat()}")


@login_required
@require_POST
def todo_delete_view(request: HttpRequest, pk: int) -> HttpResponse:
    todo = get_object_or_404(TodoItem, pk=pk, employee=request.user)
    work_date = todo.work_date
    todo.delete()

    if _wants_json(request):
        return JsonResponse({"ok": True, "deleted": True, "todo_id": pk})

    next_url = request.POST.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return redirect(next_url)
    return redirect(f"/todos/?date={work_date.isoformat()}")


@login_required
@require_POST
def todo_rename_view(request: HttpRequest, pk: int) -> HttpResponse:
    todo = get_object_or_404(TodoItem, pk=pk, employee=request.user)
    new_title = request.POST.get("title", "").strip()
    if new_title:
        todo.title = new_title[:255]
        todo.save(update_fields=["title", "updated_at"])
        messages.success(request, f"Renamed task to '{todo.title}'.")
    else:
        messages.error(request, "Task title cannot be empty.")

    next_url = request.POST.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return redirect(next_url)
    return redirect(f"/todos/?date={todo.work_date.isoformat()}")


@login_required
def team_todo_summary_view(request: HttpRequest) -> HttpResponse:
    if not (request.user.is_admin_role or request.user.is_regular_employee):
        raise PermissionDenied("Only employees and admins can view the Team To-Do Summary.")

    selected_date = _parse_iso_date(request.GET.get("date", "").strip()) or timezone.localdate()
    person_filter = request.GET.get("person", "").strip()
    project_filter = request.GET.get("project", "").strip()

    if request.user.is_admin_role:
        visible_projects = list(
            Project.objects.select_related("lead").prefetch_related("members").all()
        )
        allowed_people_qs = User.objects.filter(is_active=True).order_by(
            "first_name", "last_name", "email"
        )
    else:
        visible_projects = list(
            Project.objects.filter(Q(lead=request.user) | Q(members=request.user))
            .select_related("lead")
            .prefetch_related("members")
            .distinct()
        )
        teammate_ids: set[int] = set()
        for proj in visible_projects:
            if proj.lead_id:
                teammate_ids.add(proj.lead_id)
            for member in proj.members.all():
                teammate_ids.add(member.pk)
        mentee_ids = set(
            User.objects.filter(mentor=request.user, is_active=True).values_list("pk", flat=True)
        )
        teammate_ids |= mentee_ids
        teammate_ids.discard(request.user.pk)
        allowed_people_qs = User.objects.filter(
            pk__in=teammate_ids, is_active=True
        ).order_by("first_name", "last_name", "email")

    # Map each user ID to the visible projects they belong to
    user_projects: dict[int, list[str]] = defaultdict(list)
    project_member_ids: dict[int, set[int]] = {}
    for proj in visible_projects:
        member_ids = {m.pk for m in proj.members.all()}
        if proj.lead_id:
            member_ids.add(proj.lead_id)
        project_member_ids[proj.pk] = member_ids
        for uid in member_ids:
            user_projects[uid].append(proj.name)

    all_allowed_people = list(allowed_people_qs)
    displayed_people = all_allowed_people

    selected_project_id = int(project_filter) if project_filter.isdigit() else None
    if selected_project_id and selected_project_id in project_member_ids:
        proj_uids = project_member_ids[selected_project_id]
        displayed_people = [p for p in displayed_people if p.pk in proj_uids]
    else:
        project_filter = ""

    selected_person_id = int(person_filter) if person_filter.isdigit() else None
    if selected_person_id and any(p.pk == selected_person_id for p in displayed_people):
        displayed_people = [p for p in displayed_people if p.pk == selected_person_id]
    else:
        person_filter = ""

    todos_by_user: dict[int, list[TodoItem]] = defaultdict(list)
    if displayed_people:
        for item in TodoItem.objects.filter(
            employee__in=displayed_people, work_date=selected_date
        ).order_by("is_completed", "created_at"):
            todos_by_user[item.employee_id].append(item)

    rows = []
    for person in displayed_people:
        items = todos_by_user.get(person.pk, [])
        total = len(items)
        completed = sum(1 for item in items if item.is_completed)
        pct = int((completed / total) * 100) if total else 0
        rows.append(
            {
                "person": person,
                "items": items,
                "total": total,
                "completed": completed,
                "progress_pct": pct,
                "projects": user_projects.get(person.pk, []),
            }
        )

    return render(
        request,
        "logs/team_todo_summary.html",
        {
            "selected_date": selected_date,
            "rows": rows,
            "all_people": all_allowed_people,
            "visible_projects": visible_projects,
            "person_filter": person_filter,
            "project_filter": project_filter,
        },
    )


@role_required(User.Role.EMPLOYEE)
def employee_intern_logs_view(request: HttpRequest) -> HttpResponse:
    scope = request.GET.get("scope", "mine").strip()
    intern_id = request.GET.get("intern", "").strip()
    status_filter = request.GET.get("status", "").strip().upper()
    date_from_str = request.GET.get("date_from", "").strip()
    date_to_str = request.GET.get("date_to", "").strip()
    search_query = request.GET.get("q", "").strip()

    qs = DailyLog.objects.select_related("employee", "approved_by").filter(
        employee__role=User.Role.INTERN
    )
    if scope != "all":
        qs = qs.filter(employee__mentor=request.user)
        scope = "mine"

    if intern_id.isdigit():
        qs = qs.filter(employee_id=int(intern_id))
    if status_filter in DailyLog.Status.values:
        qs = qs.filter(status=status_filter)
    else:
        status_filter = ""

    date_from = _parse_iso_date(date_from_str)
    if date_from:
        qs = qs.filter(work_date__gte=date_from)
    date_to = _parse_iso_date(date_to_str)
    if date_to:
        qs = qs.filter(work_date__lte=date_to)

    if search_query:
        qs = qs.filter(
            Q(title__icontains=search_query)
            | Q(description__icontains=search_query)
            | Q(blocker__icontains=search_query)
            | Q(employee__email__icontains=search_query)
            | Q(employee__first_name__icontains=search_query)
            | Q(employee__last_name__icontains=search_query)
        )

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get("page"))
    attach_todos_to_logs(page_obj.object_list)

    interns = User.objects.filter(role=User.Role.INTERN).order_by(
        "first_name", "last_name", "email"
    )
    if scope == "mine":
        interns = interns.filter(mentor=request.user)

    return render(
        request,
        "logs/employee_intern_logs.html",
        {
            "page_obj": page_obj,
            "interns": interns,
            "scope": scope,
            "intern_filter": intern_id,
            "status_choices": DailyLog.Status.choices,
            "status_filter": status_filter,
            "date_from": date_from_str,
            "date_to": date_to_str,
            "search_query": search_query,
        },
    )


@admin_required
def admin_log_list_view(request: HttpRequest) -> HttpResponse:
    qs = DailyLog.objects.select_related("employee", "approved_by").all()

    employee_id = request.GET.get("employee", "").strip()
    status_filter = request.GET.get("status", "").strip().upper()
    date_from_str = request.GET.get("date_from", "").strip()
    date_to_str = request.GET.get("date_to", "").strip()
    search_query = request.GET.get("q", "").strip()

    if employee_id.isdigit():
        qs = qs.filter(employee_id=int(employee_id))
    if status_filter in DailyLog.Status.values:
        qs = qs.filter(status=status_filter)
    else:
        status_filter = ""

    date_from = _parse_iso_date(date_from_str)
    if date_from:
        qs = qs.filter(work_date__gte=date_from)

    date_to = _parse_iso_date(date_to_str)
    if date_to:
        qs = qs.filter(work_date__lte=date_to)

    if search_query:
        qs = qs.filter(
            Q(title__icontains=search_query)
            | Q(description__icontains=search_query)
            | Q(blocker__icontains=search_query)
            | Q(employee__email__icontains=search_query)
            | Q(employee__first_name__icontains=search_query)
            | Q(employee__last_name__icontains=search_query)
        )

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get("page"))
    attach_todos_to_logs(page_obj.object_list)

    employees = User.objects.filter(
        role__in=[User.Role.EMPLOYEE, User.Role.INTERN]
    ).order_by("first_name", "last_name", "email")

    return render(
        request,
        "logs/admin_log_list.html",
        {
            "page_obj": page_obj,
            "employees": employees,
            "status_choices": DailyLog.Status.choices,
            "employee_filter": employee_id,
            "status_filter": status_filter,
            "date_from": date_from_str,
            "date_to": date_to_str,
            "search_query": search_query,
        },
    )


@admin_required
@require_POST
def admin_log_approve_view(request: HttpRequest, pk: int) -> HttpResponse:
    log = get_object_or_404(DailyLog, pk=pk)

    next_url = request.POST.get("next", "")
    if not next_url or not url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}
    ):
        next_url = "admin_log_list"

    if not log.can_approve:
        messages.error(request, "Only submitted work logs can be approved.")
        return redirect(next_url)

    before_snapshot = log.to_audit_dict()
    log.status = DailyLog.Status.APPROVED
    log.approved_by = request.user
    log.approved_at = timezone.now()
    log.save(update_fields=["status", "approved_by", "approved_at", "updated_at"])

    record_audit(
        actor=request.user,
        action="log_approved",
        entity="DailyLog",
        entity_id=log.pk,
        before=before_snapshot,
        after=log.to_audit_dict(),
    )
    messages.success(request, f"Approved {log.employee}'s entry for {log.work_date}.")
    return redirect(next_url)
