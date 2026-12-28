import random

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Max, Q
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.logs.audit import record_audit

from .forms import ProjectForm, ProjectPhaseForm
from .models import PhaseSubTask, PhaseTask, Project, ProjectPhase


def _require_project_manager(project: Project, user) -> None:
    if not project.can_manage(user):
        raise PermissionDenied(
            "Only admins and members assigned to this project can modify it."
        )


def _annotate_project_metrics(qs):
    return qs.select_related("lead").prefetch_related("members", "phases").annotate(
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


def _compute_progress(project: Project) -> int:
    total = getattr(project, "phase_total", None)
    completed = getattr(project, "phase_completed", None)
    if total is None:
        phases = list(project.phases.all())
        total = len(phases)
        completed = sum(1 for p in phases if p.status == ProjectPhase.Status.COMPLETED)
    if project.status == Project.Status.COMPLETED:
        return 100
    if not total:
        return 0
    return int((completed / total) * 100)


def _wants_json(request: HttpRequest) -> bool:
    return (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or "application/json" in request.headers.get("Accept", "")
    )


def _normalize_orders(items) -> None:
    """Assign sequential 1..N order values in a single bulk UPDATE."""
    changed = []
    for idx, item in enumerate(items, start=1):
        if item.order != idx:
            item.order = idx
            changed.append(item)
    if changed:
        changed[0].__class__.objects.bulk_update(changed, ["order"])


@login_required
def project_list_view(request: HttpRequest) -> HttpResponse:
    today = timezone.localdate()
    kpi = Project.objects.aggregate(
        total=Count("id"),
        active=Count("id", filter=Q(status=Project.Status.ACTIVE)),
        completed=Count("id", filter=Q(status=Project.Status.COMPLETED)),
        overdue=Count(
            "id",
            filter=Q(target_date__lt=today) & ~Q(status=Project.Status.COMPLETED),
        ),
    )

    qs = _annotate_project_metrics(Project.objects.all())

    category_filter = request.GET.get("category", "").strip().upper()
    status_filter = request.GET.get("status", "").strip().upper()
    search_query = request.GET.get("q", "").strip()
    view_mode = request.GET.get("view", "grid").strip().lower()
    if view_mode not in ("grid", "list"):
        view_mode = "grid"

    if category_filter in Project.Category.values:
        qs = qs.filter(category=category_filter)
    else:
        category_filter = ""

    if status_filter in Project.Status.values:
        qs = qs.filter(status=status_filter)
    else:
        status_filter = ""

    if search_query:
        qs = qs.filter(
            Q(name__icontains=search_query)
            | Q(description__icontains=search_query)
            | Q(lead__first_name__icontains=search_query)
            | Q(lead__last_name__icontains=search_query)
        )

    projects = list(qs)
    user = request.user
    for proj in projects:
        proj.progress_pct = _compute_progress(proj)
        members_list = list(proj.members.all())
        team = []
        if proj.lead:
            team.append(proj.lead)
        for member in members_list:
            if not proj.lead or member.pk != proj.lead.pk:
                team.append(member)
        proj.team_preview = team[:4]
        proj.team_extra = max(0, len(team) - 4)
        proj.user_can_manage = (
            user.is_admin_role
            or proj.lead_id == user.pk
            or any(m.pk == user.pk for m in members_list)
        )
        proj.user_can_delete = proj.user_can_manage and not user.is_intern

    return render(
        request,
        "projects/project_list.html",
        {
            "projects": projects,
            "kpi": kpi,
            "category_choices": Project.Category.choices,
            "status_choices": Project.Status.choices,
            "category_filter": category_filter,
            "status_filter": status_filter,
            "search_query": search_query,
            "view_mode": view_mode,
        },
    )


@login_required
def project_detail_view(request: HttpRequest, pk: int) -> HttpResponse:
    project = get_object_or_404(
        Project.objects.select_related("lead").prefetch_related("members", "phases"),
        pk=pk,
    )
    phases = list(project.phases.all())
    phase_total = len(phases)
    phase_completed = sum(1 for p in phases if p.status == ProjectPhase.Status.COMPLETED)
    phase_in_progress = sum(1 for p in phases if p.status == ProjectPhase.Status.IN_PROGRESS)
    progress_pct = (
        100
        if project.status == Project.Status.COMPLETED
        else (int((phase_completed / phase_total) * 100) if phase_total else 0)
    )

    return render(
        request,
        "projects/project_detail.html",
        {
            "project": project,
            "phases": phases,
            "phase_total": phase_total,
            "phase_completed": phase_completed,
            "phase_in_progress": phase_in_progress,
            "progress_pct": progress_pct,
            "can_manage": project.can_manage(request.user),
            "can_delete": project.can_delete(request.user),
            "phase_form": ProjectPhaseForm(),
            "phase_statuses": ProjectPhase.Status.choices,
        },
    )


@login_required
def project_create_view(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        form = ProjectForm(request.POST)
        if form.is_valid():
            project = form.save(commit=False)
            project.created_by = request.user
            project.save()
            form.save_m2m()
            if (
                not request.user.is_admin_role
                and project.lead_id != request.user.pk
                and not project.members.filter(pk=request.user.pk).exists()
            ):
                project.members.add(request.user)
            record_audit(
                actor=request.user,
                action="project_created",
                entity="Project",
                entity_id=project.pk,
                before=None,
                after=project.to_audit_dict(),
            )
            messages.success(request, f"Project '{project.name}' created.")
            return redirect("project_detail", pk=project.pk)
    else:
        form = ProjectForm()

    return render(
        request,
        "projects/project_form.html",
        {"form": form, "is_create": True},
    )


@login_required
def project_edit_view(request: HttpRequest, pk: int) -> HttpResponse:
    project = get_object_or_404(Project, pk=pk)
    _require_project_manager(project, request.user)
    restrict_management = request.user.is_intern

    if request.method == "POST":
        before = project.to_audit_dict()
        form = ProjectForm(
            request.POST,
            instance=project,
            restrict_management=restrict_management,
        )
        if form.is_valid():
            updated = form.save()
            record_audit(
                actor=request.user,
                action="project_updated",
                entity="Project",
                entity_id=updated.pk,
                before=before,
                after=updated.to_audit_dict(),
            )
            messages.success(request, f"Updated project '{updated.name}'.")
            return redirect("project_detail", pk=updated.pk)
    else:
        form = ProjectForm(instance=project, restrict_management=restrict_management)

    return render(
        request,
        "projects/project_form.html",
        {
            "form": form,
            "project": project,
            "is_create": False,
            "restrict_management": restrict_management,
        },
    )


@login_required
@require_POST
def project_delete_view(request: HttpRequest, pk: int) -> HttpResponse:
    project = get_object_or_404(Project, pk=pk)
    if not project.can_delete(request.user):
        raise PermissionDenied(
            "Only admins and assigned employees can delete a project."
        )

    before = project.to_audit_dict()
    proj_id = project.pk
    proj_name = project.name
    project.delete()
    record_audit(
        actor=request.user,
        action="project_deleted",
        entity="Project",
        entity_id=proj_id,
        before=before,
        after=None,
    )
    messages.success(request, f"Project '{proj_name}' deleted.")
    return redirect("project_list")


@login_required
@require_POST
def phase_create_view(request: HttpRequest, pk: int) -> HttpResponse:
    project = get_object_or_404(Project, pk=pk)
    _require_project_manager(project, request.user)

    form = ProjectPhaseForm(request.POST)
    if form.is_valid():
        phase = form.save(commit=False)
        phase.project = project
        max_order = project.phases.aggregate(m=Max("order"))["m"] or 0
        phase.order = max_order + 1
        phase.save()
        messages.success(request, f"Added phase '{phase.name}'.")
    else:
        messages.error(request, "Please provide a valid phase name.")
    next_url = request.POST.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return redirect(next_url)
    return redirect("project_detail", pk=project.pk)


@login_required
@require_POST
def phase_edit_view(request: HttpRequest, pk: int, phase_pk: int) -> HttpResponse:
    project = get_object_or_404(Project, pk=pk)
    _require_project_manager(project, request.user)

    phase = get_object_or_404(ProjectPhase, pk=phase_pk, project=project)
    form = ProjectPhaseForm(request.POST, instance=phase)
    if form.is_valid():
        updated = form.save()
        messages.success(request, f"Updated phase '{updated.name}'.")
    else:
        messages.error(request, "Could not update phase. Please check the dates and name.")
    return redirect("project_detail", pk=project.pk)


@login_required
@require_POST
def phase_status_view(request: HttpRequest, pk: int, phase_pk: int) -> HttpResponse:
    project = get_object_or_404(Project, pk=pk)
    _require_project_manager(project, request.user)

    phase = get_object_or_404(ProjectPhase, pk=phase_pk, project=project)
    new_status = request.POST.get("status", "").strip().upper()
    if new_status in ProjectPhase.Status.values:
        phase.status = new_status
        phase.save(update_fields=["status"])
        messages.success(request, f"Phase '{phase.name}' marked as {phase.get_status_display()}.")

    next_url = request.POST.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        return redirect(next_url)
    return redirect("project_detail", pk=project.pk)


@login_required
@require_POST
def phase_delete_view(request: HttpRequest, pk: int, phase_pk: int) -> HttpResponse:
    project = get_object_or_404(Project, pk=pk)
    _require_project_manager(project, request.user)

    phase = get_object_or_404(ProjectPhase, pk=phase_pk, project=project)
    name = phase.name
    phase.delete()
    messages.success(request, f"Removed phase '{name}'.")
    return redirect("project_detail", pk=project.pk)


# ---------------------------------------------------------------------------
# Project To-Do Board (Project -> Phases -> Tasks -> Optional Subtasks)
# ---------------------------------------------------------------------------


@login_required
def todo_project_board_view(request: HttpRequest, pk: int) -> HttpResponse:
    project = get_object_or_404(
        Project.objects.select_related("lead").prefetch_related(
            "members",
            "phases__tasks__subtasks",
        ),
        pk=pk,
    )
    phases = list(project.phases.all())
    total_tasks = 0
    completed_tasks = 0
    phase_completed = 0
    phase_in_progress = 0
    phase_not_started = 0

    for phase in phases:
        if phase.status == ProjectPhase.Status.COMPLETED:
            phase_completed += 1
        elif phase.status == ProjectPhase.Status.IN_PROGRESS:
            phase_in_progress += 1
        else:
            phase_not_started += 1

        tasks_list = list(phase.tasks.all())
        phase.task_list = tasks_list
        phase.task_total = len(tasks_list)
        phase.task_completed = sum(1 for t in tasks_list if t.is_completed)
        total_tasks += phase.task_total
        completed_tasks += phase.task_completed

        for task in tasks_list:
            subs = list(task.subtasks.all())
            task.subtask_list = subs
            task.subtask_total = len(subs)
            task.subtask_completed = sum(1 for s in subs if s.is_completed)

    phase_total = len(phases)
    phase_progress_pct = (
        100
        if project.status == Project.Status.COMPLETED
        else (int((phase_completed / phase_total) * 100) if phase_total else 0)
    )
    task_progress_pct = int((completed_tasks / total_tasks) * 100) if total_tasks else 0

    return render(
        request,
        "projects/todo_project_board.html",
        {
            "project": project,
            "phases": phases,
            "can_manage": project.can_manage(request.user),
            "phase_statuses": ProjectPhase.Status.choices,
            "phase_total": phase_total,
            "phase_completed": phase_completed,
            "phase_in_progress": phase_in_progress,
            "phase_not_started": phase_not_started,
            "phase_progress_pct": phase_progress_pct,
            "total_tasks": total_tasks,
            "completed_tasks": completed_tasks,
            "task_progress_pct": task_progress_pct,
        },
    )


@login_required
@require_POST
def phase_task_add_view(request: HttpRequest, pk: int, phase_pk: int) -> HttpResponse:
    project = get_object_or_404(Project, pk=pk)
    _require_project_manager(project, request.user)
    phase = get_object_or_404(ProjectPhase, pk=phase_pk, project=project)

    title = request.POST.get("title", "").strip()
    if title:
        max_order = phase.tasks.aggregate(m=Max("order"))["m"] or 0
        PhaseTask.objects.create(
            phase=phase,
            title=title[:255],
            order=max_order + 1,
            created_by=request.user,
        )
        messages.success(request, f"Task added to '{phase.name}'.")
    else:
        messages.error(request, "Task title cannot be empty.")
    return redirect("todo_project_board", pk=project.pk)


@login_required
@require_POST
def phase_task_toggle_view(request: HttpRequest, pk: int, task_pk: int) -> HttpResponse:
    project = get_object_or_404(Project, pk=pk)
    _require_project_manager(project, request.user)
    task = get_object_or_404(PhaseTask, pk=task_pk, phase__project=project)

    task.is_completed = not task.is_completed
    if task.is_completed:
        task.completed_at = timezone.now()
        task.completed_by = request.user
    else:
        task.completed_at = None
        task.completed_by = None
    task.save(update_fields=["is_completed", "completed_at", "completed_by"])
    if _wants_json(request):
        return JsonResponse(
            {
                "ok": True,
                "task_id": task.pk,
                "phase_id": task.phase_id,
                "is_completed": task.is_completed,
            }
        )
    return redirect("todo_project_board", pk=project.pk)


@login_required
@require_POST
def phase_task_delete_view(request: HttpRequest, pk: int, task_pk: int) -> HttpResponse:
    project = get_object_or_404(Project, pk=pk)
    _require_project_manager(project, request.user)
    task = get_object_or_404(PhaseTask, pk=task_pk, phase__project=project)
    phase_id = task.phase_id
    task.delete()
    if _wants_json(request):
        return JsonResponse({"ok": True, "deleted": True, "task_id": task_pk, "phase_id": phase_id})
    messages.success(request, "Task removed.")
    return redirect("todo_project_board", pk=project.pk)


@login_required
@require_POST
def phase_task_move_view(request: HttpRequest, pk: int, task_pk: int) -> HttpResponse:
    project = get_object_or_404(Project, pk=pk)
    _require_project_manager(project, request.user)
    task = get_object_or_404(PhaseTask, pk=task_pk, phase__project=project)

    direction = request.POST.get("direction", "").strip().lower()
    siblings = list(task.phase.tasks.all())
    _normalize_orders(siblings)

    idx = next((i for i, t in enumerate(siblings) if t.pk == task.pk), None)
    if idx is not None:
        if direction == "up" and idx > 0:
            siblings[idx - 1], siblings[idx] = siblings[idx], siblings[idx - 1]
            _normalize_orders(siblings)
        elif direction == "down" and idx < len(siblings) - 1:
            siblings[idx + 1], siblings[idx] = siblings[idx], siblings[idx + 1]
            _normalize_orders(siblings)
    return redirect("todo_project_board", pk=project.pk)


@login_required
@require_POST
def phase_task_shuffle_view(request: HttpRequest, pk: int, phase_pk: int) -> HttpResponse:
    project = get_object_or_404(Project, pk=pk)
    _require_project_manager(project, request.user)
    phase = get_object_or_404(ProjectPhase, pk=phase_pk, project=project)

    tasks = list(phase.tasks.all())
    if len(tasks) > 1:
        original_ids = [t.pk for t in tasks]
        random.shuffle(tasks)
        if [t.pk for t in tasks] == original_ids:
            tasks.append(tasks.pop(0))
        _normalize_orders(tasks)
        messages.success(request, f"Shuffled tasks in '{phase.name}'.")
    return redirect("todo_project_board", pk=project.pk)


@login_required
@require_POST
def phase_subtask_add_view(request: HttpRequest, pk: int, task_pk: int) -> HttpResponse:
    project = get_object_or_404(Project, pk=pk)
    _require_project_manager(project, request.user)
    task = get_object_or_404(PhaseTask, pk=task_pk, phase__project=project)

    title = request.POST.get("title", "").strip()
    if title:
        max_order = task.subtasks.aggregate(m=Max("order"))["m"] or 0
        PhaseSubTask.objects.create(
            task=task,
            title=title[:255],
            order=max_order + 1,
        )
        messages.success(request, "Subtask added.")
    else:
        messages.error(request, "Subtask title cannot be empty.")
    return redirect("todo_project_board", pk=project.pk)


@login_required
@require_POST
def phase_subtask_toggle_view(
    request: HttpRequest, pk: int, subtask_pk: int
) -> HttpResponse:
    project = get_object_or_404(Project, pk=pk)
    _require_project_manager(project, request.user)
    subtask = get_object_or_404(
        PhaseSubTask, pk=subtask_pk, task__phase__project=project
    )
    subtask.is_completed = not subtask.is_completed
    if subtask.is_completed:
        subtask.completed_at = timezone.now()
        subtask.completed_by = request.user
    else:
        subtask.completed_at = None
        subtask.completed_by = None
    subtask.save(update_fields=["is_completed", "completed_at", "completed_by"])
    if _wants_json(request):
        return JsonResponse(
            {
                "ok": True,
                "subtask_id": subtask.pk,
                "task_id": subtask.task_id,
                "is_completed": subtask.is_completed,
            }
        )
    return redirect("todo_project_board", pk=project.pk)


@login_required
@require_POST
def phase_subtask_delete_view(
    request: HttpRequest, pk: int, subtask_pk: int
) -> HttpResponse:
    project = get_object_or_404(Project, pk=pk)
    _require_project_manager(project, request.user)
    subtask = get_object_or_404(
        PhaseSubTask, pk=subtask_pk, task__phase__project=project
    )
    task_id = subtask.task_id
    subtask.delete()
    if _wants_json(request):
        return JsonResponse(
            {"ok": True, "deleted": True, "subtask_id": subtask_pk, "task_id": task_id}
        )
    messages.success(request, "Subtask removed.")
    return redirect("todo_project_board", pk=project.pk)


@login_required
@require_POST
def phase_subtask_move_view(
    request: HttpRequest, pk: int, subtask_pk: int
) -> HttpResponse:
    project = get_object_or_404(Project, pk=pk)
    _require_project_manager(project, request.user)
    subtask = get_object_or_404(
        PhaseSubTask, pk=subtask_pk, task__phase__project=project
    )

    direction = request.POST.get("direction", "").strip().lower()
    siblings = list(subtask.task.subtasks.all())
    _normalize_orders(siblings)

    idx = next((i for i, s in enumerate(siblings) if s.pk == subtask.pk), None)
    if idx is not None:
        if direction == "up" and idx > 0:
            siblings[idx - 1], siblings[idx] = siblings[idx], siblings[idx - 1]
            _normalize_orders(siblings)
        elif direction == "down" and idx < len(siblings) - 1:
            siblings[idx + 1], siblings[idx] = siblings[idx], siblings[idx + 1]
            _normalize_orders(siblings)
    return redirect("todo_project_board", pk=project.pk)


@login_required
@require_POST
def phase_subtask_shuffle_view(
    request: HttpRequest, pk: int, task_pk: int
) -> HttpResponse:
    project = get_object_or_404(Project, pk=pk)
    _require_project_manager(project, request.user)
    task = get_object_or_404(PhaseTask, pk=task_pk, phase__project=project)

    subtasks = list(task.subtasks.all())
    if len(subtasks) > 1:
        original_ids = [s.pk for s in subtasks]
        random.shuffle(subtasks)
        if [s.pk for s in subtasks] == original_ids:
            subtasks.append(subtasks.pop(0))
        _normalize_orders(subtasks)
        messages.success(request, f"Shuffled subtasks in '{task.title}'.")
    return redirect("todo_project_board", pk=project.pk)


@login_required
@require_POST
def phase_rename_view(request: HttpRequest, pk: int, phase_pk: int) -> HttpResponse:
    project = get_object_or_404(Project, pk=pk)
    _require_project_manager(project, request.user)
    phase = get_object_or_404(ProjectPhase, pk=phase_pk, project=project)

    new_name = request.POST.get("title", "").strip()
    if new_name:
        phase.name = new_name[:160]
        phase.save(update_fields=["name"])
        messages.success(request, f"Renamed phase to '{phase.name}'.")
    else:
        messages.error(request, "Phase name cannot be empty.")
    return redirect("todo_project_board", pk=project.pk)


@login_required
@require_POST
def phase_task_rename_view(request: HttpRequest, pk: int, task_pk: int) -> HttpResponse:
    project = get_object_or_404(Project, pk=pk)
    _require_project_manager(project, request.user)
    task = get_object_or_404(PhaseTask, pk=task_pk, phase__project=project)

    new_title = request.POST.get("title", "").strip()
    if new_title:
        task.title = new_title[:255]
        task.save(update_fields=["title"])
        messages.success(request, f"Renamed task to '{task.title}'.")
    else:
        messages.error(request, "Task title cannot be empty.")
    return redirect("todo_project_board", pk=project.pk)


@login_required
@require_POST
def phase_subtask_rename_view(
    request: HttpRequest, pk: int, subtask_pk: int
) -> HttpResponse:
    project = get_object_or_404(Project, pk=pk)
    _require_project_manager(project, request.user)
    subtask = get_object_or_404(
        PhaseSubTask, pk=subtask_pk, task__phase__project=project
    )

    new_title = request.POST.get("title", "").strip()
    if new_title:
        subtask.title = new_title[:255]
        subtask.save(update_fields=["title"])
        messages.success(request, f"Renamed subtask to '{subtask.title}'.")
    else:
        messages.error(request, "Subtask title cannot be empty.")
    return redirect("todo_project_board", pk=project.pk)
