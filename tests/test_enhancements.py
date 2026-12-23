import json
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User, generate_temp_password
from apps.logs.models import AuditLog, DailyLog, TodoItem


@pytest.mark.django_db
class TestTempPasswordAndFirstLogin:
    def test_generate_temp_password_format(self):
        assert generate_temp_password("user@company.com") == "user@1234"
        assert generate_temp_password("Rohan.Dev@company.com") == "rohan.dev@1234"

    def test_admin_create_user_auto_generates_temp_password_and_shows_once(
        self, client, admin_user
    ):
        client.force_login(admin_user)
        resp = client.post(
            reverse("user_create"),
            {
                "email": "alice@company.com",
                "first_name": "Alice",
                "last_name": "Smith",
                "role": User.Role.EMPLOYEE,
                "department": "Engineering",
                "designation": "Developer",
                "password": "",
                "is_active": "on",
            },
            follow=True,
        )
        assert resp.status_code == 200
        created = User.objects.get(email="alice@company.com")
        assert created.must_change_password is True
        assert created.check_password("alice@1234")
        assert b"alice@1234" in resp.content

        # Reloading user_list no longer shows the one-time banner
        resp2 = client.get(reverse("user_list"))
        assert b"alice@1234" not in resp2.content

    @pytest.mark.parametrize(
        "role,target_url_name",
        [
            (User.Role.ADMIN, "admin_home"),
            (User.Role.EMPLOYEE, "home"),
            (User.Role.INTERN, "my_logs"),
        ],
    )
    def test_must_change_password_enforced_for_all_roles(
        self, client, role, target_url_name
    ):
        user = User.objects.create_user(
            email=f"{role.lower()}1@company.com",
            password="temp@1234",
            role=role,
            must_change_password=True,
        )
        client.force_login(user)

        resp = client.get(reverse(target_url_name))
        assert resp.status_code == 302
        assert resp.url == reverse("password_change")

        # Changing password clears the flag
        change_resp = client.post(
            reverse("password_change"),
            {
                "old_password": "temp@1234",
                "new_password1": "MyNewSecurePass99!",
                "new_password2": "MyNewSecurePass99!",
            },
        )
        assert change_resp.status_code == 302
        user.refresh_from_db()
        assert user.must_change_password is False
        assert AuditLog.objects.filter(
            action="password_changed", entity="User", entity_id=user.pk
        ).exists()


@pytest.mark.django_db
class TestAdminResetPasswordAndDeleteUser:
    def test_admin_can_reset_password_and_non_admin_gets_403(
        self, client, admin_user, employee_user, intern_user
    ):
        client.force_login(employee_user)
        assert (
            client.get(reverse("user_reset_password", args=[intern_user.pk])).status_code
            == 403
        )

        client.force_login(admin_user)
        resp = client.post(
            reverse("user_reset_password", args=[employee_user.pk]),
            {"new_password": ""},
            follow=True,
        )
        assert resp.status_code == 200
        employee_user.refresh_from_db()
        assert employee_user.must_change_password is True
        assert employee_user.check_password("emp@1234")
        assert b"emp@1234" in resp.content
        assert AuditLog.objects.filter(
            action="password_reset_by_admin", entity="User", entity_id=employee_user.pk
        ).exists()

    def test_admin_can_delete_other_user_but_not_self(
        self, client, admin_user, other_employee
    ):
        client.force_login(other_employee)
        assert client.post(reverse("user_delete", args=[admin_user.pk])).status_code == 403

        client.force_login(admin_user)
        # Cannot delete self
        client.post(reverse("user_delete", args=[admin_user.pk]))
        assert User.objects.filter(pk=admin_user.pk).exists()

        # Can delete another user
        target_pk = other_employee.pk
        resp = client.post(reverse("user_delete", args=[target_pk]))
        assert resp.status_code == 302
        assert not User.objects.filter(pk=target_pk).exists()
        assert AuditLog.objects.filter(
            action="user_deleted", entity="User", entity_id=target_pk
        ).exists()

    def test_assigned_intern_counts_visible_on_user_list_and_dashboards(
        self, client, admin_user, employee_user, intern_user
    ):
        # intern_user is assigned to employee_user
        client.force_login(admin_user)
        resp = client.get(reverse("user_list"))
        assert resp.status_code == 200
        assert b"1 intern" in resp.content

        client.force_login(employee_user)
        dash = client.get(reverse("home"))
        assert dash.status_code == 200
        assert dash.context["assigned_interns_count"] == 1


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
    def test_intern_gets_403_on_employee_intern_panel(self, client, intern_user):
        client.force_login(intern_user)
        assert client.get(reverse("employee_intern_list")).status_code == 403
        assert client.get(reverse("employee_intern_create")).status_code == 403
        assert client.get(reverse("employee_intern_logs")).status_code == 403

    def test_employee_can_add_intern_reset_password_and_view_intern_logs(
        self, client, employee_user, other_employee
    ):
        client.force_login(employee_user)

        # Add intern via Employee panel
        resp = client.post(
            reverse("employee_intern_create"),
            {
                "email": "newintern2@company.com",
                "first_name": "Tara",
                "last_name": "Intern",
                "department": "Engineering",
                "designation": "Backend Intern",
                "password": "",
            },
            follow=True,
        )
        assert resp.status_code == 200
        intern = User.objects.get(email="newintern2@company.com")
        assert intern.role == User.Role.INTERN
        assert intern.mentor == employee_user
        assert intern.must_change_password is True
        assert intern.check_password("newintern2@1234")
        assert b"newintern2@1234" in resp.content

        # Reset intern password via Employee panel
        reset_resp = client.post(
            reverse("employee_intern_reset_password", args=[intern.pk]),
            {"new_password": "CustomTemp@123"},
        )
        assert reset_resp.status_code == 302
        intern.refresh_from_db()
        assert intern.check_password("CustomTemp@123")
        assert intern.must_change_password is True

        # Cannot reset another employee's password via intern endpoint
        assert (
            client.post(
                reverse("employee_intern_reset_password", args=[other_employee.pk]),
                {"new_password": "Hack@1234"},
            ).status_code
            == 404
        )

        # Visibility: employee sees intern's log, not other employee's log
        today = timezone.localdate()
        DailyLog.objects.create(
            employee=intern,
            work_date=today,
            title="Intern API task",
            description="Intern detailed notes",
            hours_spent=Decimal("6.0"),
            status=DailyLog.Status.SUBMITTED,
        )
        DailyLog.objects.create(
            employee=other_employee,
            work_date=today,
            title="Private Employee Task",
            description="Should not show in intern logs",
            hours_spent=Decimal("8.0"),
            status=DailyLog.Status.SUBMITTED,
        )

        logs_resp = client.get(reverse("employee_intern_logs"))
        assert logs_resp.status_code == 200
        assert b"Intern API task" in logs_resp.content
        assert b"Private Employee Task" not in logs_resp.content
