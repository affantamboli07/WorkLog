from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.logs.models import AuditLog, TodoItem
from apps.projects.models import PhaseSubTask, PhaseTask, Project, ProjectPhase


@pytest.mark.django_db
class TestProjects:
    def test_admin_can_create_project_and_manage_phases(
        self, client, admin_user, employee_user, intern_user
    ):
        client.force_login(admin_user)
        today = timezone.localdate()

        resp = client.post(
            reverse("project_create"),
            {
                "name": "Employee Management System",
                "category": Project.Category.INTERNAL,
                "status": Project.Status.ACTIVE,
                "priority": Project.Priority.HIGH,
                "description": "Server-rendered Django 5 work tracking platform.",
                "lead": employee_user.pk,
                "members": [employee_user.pk, intern_user.pk],
                "start_date": today.isoformat(),
                "target_date": (today + timedelta(days=30)).isoformat(),
            },
        )
        assert resp.status_code == 302
        project = Project.objects.get(name="Employee Management System")
        assert project.lead == employee_user
        assert AuditLog.objects.filter(
            action="project_created", entity="Project", entity_id=project.pk
        ).exists()

        # Add 2 phases and complete 1 -> 50% progress
        client.post(
            reverse("phase_create", args=[project.pk]),
            {
                "name": "Phase 1 — Auth",
                "status": ProjectPhase.Status.COMPLETED,
                "description": "Custom user and roles",
            },
        )
        client.post(
            reverse("phase_create", args=[project.pk]),
            {
                "name": "Phase 2 — Logs",
                "status": ProjectPhase.Status.IN_PROGRESS,
                "description": "Daily logs and approvals",
            },
        )

        detail_resp = client.get(reverse("project_detail", args=[project.pk]))
        assert detail_resp.status_code == 200
        assert detail_resp.context["progress_pct"] == 50

        # Grid and List views both render cleanly
        grid_resp = client.get(reverse("project_list"), {"view": "grid"})
        assert grid_resp.status_code == 200
        assert b"Employee Management System" in grid_resp.content

        list_resp = client.get(reverse("project_list"), {"view": "list"})
        assert list_resp.status_code == 200
        assert b"50%" in list_resp.content

    def test_assigned_members_and_admins_can_edit_while_unassigned_get_403(
        self, client, admin_user, employee_user, other_employee, intern_user
    ):
        today = timezone.localdate()
        end_date = today + timedelta(days=10)

        # Employee creates a project -> auto-assigned as member
        client.force_login(employee_user)
        resp = client.post(
            reverse("project_create"),
            {
                "name": "Employee Initiative",
                "category": Project.Category.INTERNAL,
                "status": Project.Status.ACTIVE,
                "priority": Project.Priority.MEDIUM,
                "description": "Created by employee.",
                "members": [intern_user.pk],
            },
        )
        assert resp.status_code == 302
        project = Project.objects.get(name="Employee Initiative")
        assert project.members.filter(pk=employee_user.pk).exists()
        assert project.members.filter(pk=intern_user.pk).exists()

        # Assigned employee can add & edit phase dates
        client.post(
            reverse("phase_create", args=[project.pk]),
            {
                "name": "Initial Phase",
                "status": ProjectPhase.Status.NOT_STARTED,
                "start_date": today.isoformat(),
                "due_date": end_date.isoformat(),
            },
        )
        phase = project.phases.get(name="Initial Phase")

        # Assigned intern can edit phase start/end dates & status
        client.force_login(intern_user)
        new_due = today + timedelta(days=14)
        edit_resp = client.post(
            reverse("phase_edit", args=[project.pk, phase.pk]),
            {
                "name": "Initial Phase Updated",
                "status": ProjectPhase.Status.IN_PROGRESS,
                "start_date": today.isoformat(),
                "due_date": new_due.isoformat(),
                "description": "Adjusted timeline",
            },
        )
        assert edit_resp.status_code == 302
        phase.refresh_from_db()
        assert phase.name == "Initial Phase Updated"
        assert phase.due_date == new_due
        assert phase.status == ProjectPhase.Status.IN_PROGRESS

        # Unassigned employee can view but gets 403 on all mutations
        client.force_login(other_employee)
        assert client.get(reverse("project_detail", args=[project.pk])).status_code == 200
        assert client.get(reverse("project_edit", args=[project.pk])).status_code == 403
        assert (
            client.post(
                reverse("phase_create", args=[project.pk]),
                {"name": "Blocked Phase", "status": ProjectPhase.Status.NOT_STARTED},
            ).status_code
            == 403
        )
        assert (
            client.post(
                reverse("phase_edit", args=[project.pk, phase.pk]),
                {"name": "Hijacked", "status": ProjectPhase.Status.COMPLETED},
            ).status_code
            == 403
        )
        assert (
            client.post(
                reverse("phase_status", args=[project.pk, phase.pk]),
                {"status": ProjectPhase.Status.COMPLETED},
            ).status_code
            == 403
        )
        assert (
            client.post(reverse("phase_delete", args=[project.pk, phase.pk])).status_code
            == 403
        )
        assert client.post(reverse("project_delete", args=[project.pk])).status_code == 403

        # Admin (even though NOT assigned to this employee project) can edit & delete it
        client.force_login(admin_user)
        assert client.get(reverse("project_edit", args=[project.pk])).status_code == 200
        assert (
            client.post(
                reverse("phase_status", args=[project.pk, phase.pk]),
                {"status": ProjectPhase.Status.COMPLETED},
            ).status_code
            == 302
        )
        phase.refresh_from_db()
        assert phase.status == ProjectPhase.Status.COMPLETED
        assert client.post(reverse("project_delete", args=[project.pk])).status_code == 302
        assert not Project.objects.filter(pk=project.pk).exists()

    def test_todo_project_tiles_and_phase_task_subtask_workflow(
        self, client, admin_user, employee_user, other_employee
    ):
        assigned_proj = Project.objects.create(
            name="Client Portal Revamp",
            category=Project.Category.CLIENT,
            status=Project.Status.ACTIVE,
            lead=employee_user,
            created_by=admin_user,
        )
        Project.objects.create(
            name="Secret R&D",
            category=Project.Category.RD,
            status=Project.Status.PLANNING,
            lead=other_employee,
            created_by=admin_user,
        )
        p1 = ProjectPhase.objects.create(
            project=assigned_proj,
            name="Phase 1: Wireframes",
            status=ProjectPhase.Status.COMPLETED,
            order=1,
        )
        p2 = ProjectPhase.objects.create(
            project=assigned_proj,
            name="Phase 2: Backend API",
            status=ProjectPhase.Status.IN_PROGRESS,
            order=2,
        )
        ProjectPhase.objects.create(
            project=assigned_proj,
            name="Phase 3: QA",
            status=ProjectPhase.Status.NOT_STARTED,
            order=3,
        )

        # Employee sees only assigned project tile in /todos/
        client.force_login(employee_user)
        todos_resp = client.get(reverse("my_todos"))
        assert todos_resp.status_code == 200
        body = todos_resp.content.decode()
        assert "Client Portal Revamp" in body
        assert "Secret R&D" not in body
        assert reverse("todo_project_board", args=[assigned_proj.pk]) in body

        # Open project to-do board: project name + phase statuses visible
        board_url = reverse("todo_project_board", args=[assigned_proj.pk])
        board_resp = client.get(board_url)
        assert board_resp.status_code == 200
        board_html = board_resp.content.decode()
        assert "Client Portal Revamp" in board_html
        assert "Phase 1: Wireframes" in board_html
        assert "Phase 2: Backend API" in board_html
        assert "Phase 3: QA" in board_html

        # Add two tasks to Phase 2
        assert (
            client.post(
                reverse("phase_task_add", args=[assigned_proj.pk, p2.pk]),
                {"title": "Build auth endpoints"},
            ).status_code
            == 302
        )
        assert (
            client.post(
                reverse("phase_task_add", args=[assigned_proj.pk, p2.pk]),
                {"title": "Write API tests"},
            ).status_code
            == 302
        )
        t1, t2 = list(PhaseTask.objects.filter(phase=p2).order_by("order"))
        assert (t1.title, t2.title) == ("Build auth endpoints", "Write API tests")

        # Toggle task completion
        client.post(reverse("phase_task_toggle", args=[assigned_proj.pk, t1.pk]))
        t1.refresh_from_db()
        assert t1.is_completed is True

        # Move t2 up -> order swaps
        client.post(
            reverse("phase_task_move", args=[assigned_proj.pk, t2.pk]),
            {"direction": "up"},
        )
        reordered = list(PhaseTask.objects.filter(phase=p2).order_by("order"))
        assert [t.pk for t in reordered] == [t2.pk, t1.pk]

        # Shuffle tasks changes order (since 2 items, guaranteed to change)
        before_shuffle = [t.pk for t in PhaseTask.objects.filter(phase=p2).order_by("order")]
        client.post(reverse("phase_task_shuffle", args=[assigned_proj.pk, p2.pk]))
        after_shuffle = [t.pk for t in PhaseTask.objects.filter(phase=p2).order_by("order")]
        assert after_shuffle != before_shuffle

        # Add two optional subtasks under t1, toggle, move, shuffle, remove
        client.post(
            reverse("phase_subtask_add", args=[assigned_proj.pk, t1.pk]),
            {"title": "Add JWT refresh"},
        )
        client.post(
            reverse("phase_subtask_add", args=[assigned_proj.pk, t1.pk]),
            {"title": "Rate-limit login"},
        )
        s1, s2 = list(PhaseSubTask.objects.filter(task=t1).order_by("order"))
        client.post(reverse("phase_subtask_toggle", args=[assigned_proj.pk, s1.pk]))
        s1.refresh_from_db()
        assert s1.is_completed is True

        client.post(
            reverse("phase_subtask_move", args=[assigned_proj.pk, s2.pk]),
            {"direction": "up"},
        )
        assert [s.pk for s in PhaseSubTask.objects.filter(task=t1).order_by("order")] == [
            s2.pk,
            s1.pk,
        ]

        before_sub_shuffle = [s.pk for s in PhaseSubTask.objects.filter(task=t1).order_by("order")]
        client.post(reverse("phase_subtask_shuffle", args=[assigned_proj.pk, t1.pk]))
        after_sub_shuffle = [s.pk for s in PhaseSubTask.objects.filter(task=t1).order_by("order")]
        assert after_sub_shuffle != before_sub_shuffle

        # Unassigned employee gets 403 on all task/subtask mutations
        client.force_login(other_employee)
        assert client.get(board_url).status_code == 200
        assert (
            client.post(
                reverse("phase_task_add", args=[assigned_proj.pk, p2.pk]),
                {"title": "Unauthorized"},
            ).status_code
            == 403
        )
        assert (
            client.post(reverse("phase_task_toggle", args=[assigned_proj.pk, t1.pk])).status_code
            == 403
        )
        assert (
            client.post(reverse("phase_task_shuffle", args=[assigned_proj.pk, p2.pk])).status_code
            == 403
        )
        assert (
            client.post(
                reverse("phase_subtask_add", args=[assigned_proj.pk, t1.pk]),
                {"title": "Unauthorized sub"},
            ).status_code
            == 403
        )
        assert (
            client.post(reverse("phase_subtask_delete", args=[assigned_proj.pk, s1.pk])).status_code
            == 403
        )

        # Admin sees all project tiles and can remove subtasks & tasks on any project
        client.force_login(admin_user)
        admin_todos = client.get(reverse("my_todos")).content.decode()
        assert "Client Portal Revamp" in admin_todos
        assert "Secret R&amp;D" in admin_todos

        assert (
            client.post(reverse("phase_subtask_delete", args=[assigned_proj.pk, s1.pk])).status_code
            == 302
        )
        assert not PhaseSubTask.objects.filter(pk=s1.pk).exists()

        assert (
            client.post(reverse("phase_task_delete", args=[assigned_proj.pk, t2.pk])).status_code
            == 302
        )
        assert not PhaseTask.objects.filter(pk=t2.pk).exists()
        assert p1.status == ProjectPhase.Status.COMPLETED

    def test_intern_cannot_change_project_management_fields_or_delete(
        self, client, admin_user, employee_user, other_employee, intern_user
    ):
        today = timezone.localdate()
        original_target = today + timedelta(days=14)
        project = Project.objects.create(
            name="Core Platform",
            category=Project.Category.INTERNAL,
            status=Project.Status.ACTIVE,
            priority=Project.Priority.MEDIUM,
            description="Initial brief",
            start_date=today,
            target_date=original_target,
            lead=employee_user,
            created_by=admin_user,
        )
        project.members.add(intern_user)

        # Intern sees Edit Project, NOT Delete Project, and restricted fields are disabled
        client.force_login(intern_user)
        list_html = client.get(reverse("project_list")).content.decode()
        assert "Edit Project" in list_html
        assert "Delete Project" not in list_html

        edit_url = reverse("project_edit", args=[project.pk])
        get_resp = client.get(edit_url)
        assert get_resp.status_code == 200
        form = get_resp.context["form"]
        for field_name in (
            "name",
            "category",
            "status",
            "priority",
            "description",
            "start_date",
            "target_date",
            "lead",
            "members",
        ):
            assert form.fields[field_name].disabled is True

        # Even if intern tampers with POST payload, restricted fields stay unchanged
        post_resp = client.post(
            edit_url,
            {
                "name": "Core Platform v2",
                "description": "Updated notes",
                "category": Project.Category.CLIENT,
                "status": Project.Status.COMPLETED,
                "priority": Project.Priority.HIGH,
                "start_date": (today + timedelta(days=5)).isoformat(),
                "target_date": (today + timedelta(days=30)).isoformat(),
                "lead": intern_user.pk,
                "members": [other_employee.pk],
            },
        )
        assert post_resp.status_code == 302
        project.refresh_from_db()
        assert project.name == "Core Platform"
        assert project.description == "Initial brief"
        assert project.category == Project.Category.INTERNAL
        assert project.status == Project.Status.ACTIVE
        assert project.priority == Project.Priority.MEDIUM
        assert project.start_date == today
        assert project.target_date == original_target
        assert project.lead_id == employee_user.pk
        assert list(project.members.values_list("pk", flat=True)) == [intern_user.pk]

        # Intern gets 403 on project delete
        assert client.post(reverse("project_delete", args=[project.pk])).status_code == 403
        assert Project.objects.filter(pk=project.pk).exists()

        # Assigned employee CAN change category, status, priority, lead, and members
        client.force_login(employee_user)
        emp_resp = client.post(
            edit_url,
            {
                "name": "Core Platform v2",
                "description": "Updated notes",
                "category": Project.Category.PRODUCT,
                "status": Project.Status.ON_HOLD,
                "priority": Project.Priority.HIGH,
                "lead": other_employee.pk,
                "members": [employee_user.pk, intern_user.pk],
            },
        )
        assert emp_resp.status_code == 302
        project.refresh_from_db()
        assert project.category == Project.Category.PRODUCT
        assert project.status == Project.Status.ON_HOLD
        assert project.priority == Project.Priority.HIGH
        assert project.lead_id == other_employee.pk
        assert set(project.members.values_list("pk", flat=True)) == {
            employee_user.pk,
            intern_user.pk,
        }

        # Admin can also edit and delete
        client.force_login(admin_user)
        assert client.post(reverse("project_delete", args=[project.pk])).status_code == 302
        assert not Project.objects.filter(pk=project.pk).exists()

    def test_team_todo_summary_button_and_role_scoping(
        self, client, admin_user, employee_user, other_employee, intern_user
    ):
        today = timezone.localdate()
        shared_project = Project.objects.create(
            name="Shared App",
            category=Project.Category.INTERNAL,
            status=Project.Status.ACTIVE,
            lead=employee_user,
            created_by=admin_user,
        )
        shared_project.members.add(intern_user)

        Project.objects.create(
            name="Other Team App",
            category=Project.Category.CLIENT,
            status=Project.Status.ACTIVE,
            lead=other_employee,
            created_by=admin_user,
        )

        TodoItem.objects.create(
            employee=intern_user, work_date=today, title="Intern task 1", is_completed=True
        )
        TodoItem.objects.create(
            employee=intern_user, work_date=today, title="Intern task 2", is_completed=False
        )
        TodoItem.objects.create(
            employee=other_employee, work_date=today, title="Other emp task", is_completed=True
        )
        TodoItem.objects.create(
            employee=admin_user, work_date=today, title="Admin review task", is_completed=False
        )

        summary_url = reverse("team_todo_summary")

        # Intern does NOT see button and gets 403 on /todos/team/
        client.force_login(intern_user)
        assert summary_url not in client.get(reverse("my_todos")).content.decode()
        assert client.get(summary_url).status_code == 403

        # Employee sees button and ONLY teammates on shared project (intern_user), not other_employee/admin
        client.force_login(employee_user)
        assert summary_url in client.get(reverse("my_todos")).content.decode()
        emp_resp = client.get(summary_url)
        assert emp_resp.status_code == 200
        emp_html = emp_resp.content.decode()
        assert intern_user.email in emp_html
        assert "Intern task 1" in emp_html
        assert "1 / 2" in emp_html
        assert other_employee.email not in emp_html
        assert admin_user.email not in emp_html

        # Admin sees button and EVERYONE (admins, employees, interns)
        client.force_login(admin_user)
        assert summary_url in client.get(reverse("my_todos")).content.decode()
        admin_resp = client.get(summary_url)
        assert admin_resp.status_code == 200
        admin_html = admin_resp.content.decode()
        assert admin_user.email in admin_html
        assert employee_user.email in admin_html
        assert other_employee.email in admin_html
        assert intern_user.email in admin_html
        assert "Admin review task" in admin_html
        assert "Other emp task" in admin_html

        # Admin project filter narrows to members of shared_project only
        filtered_html = client.get(f"{summary_url}?project={shared_project.pk}").content.decode()
        assert intern_user.email in filtered_html
        assert employee_user.email in filtered_html
        assert other_employee.email not in filtered_html

    def test_inline_rename_phase_task_subtask_and_daily_todo(
        self, client, admin_user, employee_user, other_employee
    ):
        today = timezone.localdate()
        project = Project.objects.create(
            name="Rename Demo",
            category=Project.Category.INTERNAL,
            status=Project.Status.ACTIVE,
            lead=employee_user,
            created_by=admin_user,
        )
        phase = ProjectPhase.objects.create(
            project=project,
            name="Frontend",
            status=ProjectPhase.Status.IN_PROGRESS,
            order=1,
        )
        task = PhaseTask.objects.create(
            phase=phase,
            title="Old Task",
            order=1,
            created_by=employee_user,
        )
        subtask = PhaseSubTask.objects.create(
            task=task,
            title="Old Subtask",
            order=1,
        )
        daily = TodoItem.objects.create(
            employee=employee_user,
            work_date=today,
            title="Old Daily",
        )

        # Unassigned user gets 403 on project renames and 404 on someone else's daily todo
        client.force_login(other_employee)
        assert (
            client.post(
                reverse("phase_rename", args=[project.pk, phase.pk]), {"title": "Bad"}
            ).status_code
            == 403
        )
        assert (
            client.post(
                reverse("phase_task_rename", args=[project.pk, task.pk]), {"title": "Bad"}
            ).status_code
            == 403
        )
        assert (
            client.post(
                reverse("phase_subtask_rename", args=[project.pk, subtask.pk]), {"title": "Bad"}
            ).status_code
            == 403
        )
        assert (
            client.post(reverse("todo_rename", args=[daily.pk]), {"title": "Bad"}).status_code == 404
        )

        # Assigned employee sees rename hooks and can rename all four items
        client.force_login(employee_user)
        board_html = client.get(reverse("todo_project_board", args=[project.pk])).content.decode()
        assert "wl-renameable" in board_html
        assert "inline_rename.js" in board_html

        todos_html = client.get(reverse("my_todos")).content.decode()
        assert "wl-renameable" in todos_html
        assert "inline_rename.js" in todos_html

        assert (
            client.post(
                reverse("phase_rename", args=[project.pk, phase.pk]),
                {"title": "Frontend UI"},
            ).status_code
            == 302
        )
        assert (
            client.post(
                reverse("phase_task_rename", args=[project.pk, task.pk]),
                {"title": "Build navbar"},
            ).status_code
            == 302
        )
        assert (
            client.post(
                reverse("phase_subtask_rename", args=[project.pk, subtask.pk]),
                {"title": "Add role badge"},
            ).status_code
            == 302
        )
        assert (
            client.post(
                reverse("todo_rename", args=[daily.pk]),
                {"title": "Daily standup notes"},
            ).status_code
            == 302
        )

        phase.refresh_from_db()
        task.refresh_from_db()
        subtask.refresh_from_db()
        daily.refresh_from_db()
        assert phase.name == "Frontend UI"
        assert task.title == "Build navbar"
        assert subtask.title == "Add role badge"
        assert daily.title == "Daily standup notes"

    def test_new_log_entry_auto_summarizes_completed_tasks_and_subtasks(
        self, client, admin_user, employee_user, other_employee
    ):
        today = timezone.localdate()
        project = Project.objects.create(
            name="Employee Management System",
            category=Project.Category.INTERNAL,
            status=Project.Status.ACTIVE,
            lead=employee_user,
            created_by=admin_user,
        )
        project.members.add(other_employee)
        phase = ProjectPhase.objects.create(
            project=project,
            name="Frontend",
            status=ProjectPhase.Status.IN_PROGRESS,
            order=1,
        )
        t_done = PhaseTask.objects.create(
            phase=phase, title="Build sidebar navigation", order=1, created_by=employee_user
        )
        t_pending = PhaseTask.objects.create(
            phase=phase, title="Unfinished task", order=2, created_by=employee_user
        )
        sub_done = PhaseSubTask.objects.create(
            task=t_done, title="Add cobalt theme CSS", order=1
        )
        t_other = PhaseTask.objects.create(
            phase=phase, title="Teammate task", order=3, created_by=other_employee
        )

        # Teammate completes their own task (should NOT appear in employee_user's summary)
        client.force_login(other_employee)
        client.post(reverse("phase_task_toggle", args=[project.pk, t_other.pk]))

        # employee_user completes t_done, sub_done, and a daily todo (leaving t_pending incomplete)
        client.force_login(employee_user)
        client.post(reverse("phase_task_toggle", args=[project.pk, t_done.pk]))
        client.post(reverse("phase_subtask_toggle", args=[project.pk, sub_done.pk]))
        TodoItem.objects.create(
            employee=employee_user,
            work_date=today,
            title="Review intern PR",
            is_completed=True,
        )
        TodoItem.objects.create(
            employee=employee_user,
            work_date=today,
            title="Pending daily item",
            is_completed=False,
        )

        # Open New Work Log Entry -> auto-filled title and description
        resp = client.get(reverse("log_create"))
        assert resp.status_code == 200
        assert resp.context["auto_summary_count"] == 3
        initial = resp.context["form"].initial
        assert "Employee Management System" in initial["title"]
        desc = initial["description"]
        assert "Employee Management System — Frontend" in desc
        assert "Build sidebar navigation" in desc
        assert "Add cobalt theme CSS" in desc
        assert "Review intern PR" in desc
        assert t_pending.title not in desc
        assert "Pending daily item" not in desc
        assert "Teammate task" not in desc
