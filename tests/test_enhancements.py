import json

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.logs.models import DailyLog, TodoItem


@pytest.mark.django_db
class TestBlockerModalAndTodoList:
    def test_blocker_saved_and_full_details_embedded_in_modal_json(
        self, client, admin_user, employee_user
    ):
        long_notes = (
            "Worked with APIs Notes: admin/endpoint/v2/users — " + ("detail " * 40)
        ).strip()
        blocker_text = "Blocked by staging SSL certificate expiration on gateway."
        today = timezone.localdate()

        TodoItem.objects.create(
            employee=employee_user, work_date=today, title="Task 1", is_completed=True
        )
        TodoItem.objects.create(
            employee=employee_user, work_date=today, title="Task 2", is_completed=False
        )

        client.force_login(employee_user)
        resp = client.post(
            reverse("log_create"),
            {
                "work_date": today.isoformat(),
                "title": "Worked with APIs",
                "description": long_notes,
                "blocker": blocker_text,
                "hours_spent": "8.0",
                "submit_action": "submit",
            },
        )
        assert resp.status_code == 302
        log = DailyLog.objects.get(employee=employee_user, work_date=today)
        assert log.blocker == blocker_text

        client.force_login(admin_user)
        admin_resp = client.get(reverse("admin_log_list"))
        assert admin_resp.status_code == 200
        entry = admin_resp.context["page_obj"].object_list[0]
        payload = json.loads(entry.detail_json)
        assert payload["description"] == long_notes
        assert payload["blocker"] == blocker_text
        assert payload["todo_completed"] == 1
        assert payload["todo_total"] == 2

    def test_todo_list_progress_and_isolation(self, client, employee_user, other_employee):
        client.force_login(employee_user)
        today = timezone.localdate()

        for i in range(6):
            client.post(
                reverse("my_todos"),
                {"title": f"Task {i + 1}", "work_date": today.isoformat()},
            )

        todos = list(TodoItem.objects.filter(employee=employee_user, work_date=today))
        assert len(todos) == 6

        for item in todos[:4]:
            client.post(reverse("todo_toggle", args=[item.pk]))

        resp = client.get(reverse("my_todos"), {"date": today.isoformat()})
        assert resp.status_code == 200
        assert resp.context["completed_count"] == 4
        assert resp.context["total_count"] == 6

        # Other employee cannot toggle or delete someone else's task
        client.force_login(other_employee)
        assert client.post(reverse("todo_toggle", args=[todos[0].pk])).status_code == 404
        assert client.post(reverse("todo_delete", args=[todos[0].pk])).status_code == 404


@pytest.mark.django_db
class TestEmployeeInternPanelAndVisibility:
    def test_intern_cannot_open_mentor_panel(self, client, intern_user):
        client.force_login(intern_user)
        assert client.get(reverse("employee_intern_list")).status_code == 403

    def test_employee_sees_only_assigned_interns(
        self, client, employee_user, intern_user, other_employee
    ):
        other = User.objects.create_user(
            email="other-intern@example.com", role="INTERN", mentor=other_employee
        )
        client.force_login(intern_user)
        client.force_login(other)
        client.force_login(employee_user)
        response = client.get(reverse("employee_intern_list"), {"scope": "all"})
        assert response.status_code == 200
        assert intern_user.email.encode() in response.content
        assert other.email.encode() not in response.content
