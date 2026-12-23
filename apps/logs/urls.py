from django.urls import path

from . import views

urlpatterns = [
    path("logs/", views.my_logs_view, name="my_logs"),
    path("logs/new/", views.log_create_view, name="log_create"),
    path("logs/<int:pk>/edit/", views.log_edit_view, name="log_edit"),
    path("logs/<int:pk>/delete/", views.log_delete_view, name="log_delete"),
    path("todos/", views.my_todos_view, name="my_todos"),
    path("todos/team/", views.team_todo_summary_view, name="team_todo_summary"),
    path("todos/<int:pk>/toggle/", views.todo_toggle_view, name="todo_toggle"),
    path("todos/<int:pk>/rename/", views.todo_rename_view, name="todo_rename"),
    path("todos/<int:pk>/delete/", views.todo_delete_view, name="todo_delete"),
    path("interns/logs/", views.employee_intern_logs_view, name="employee_intern_logs"),
    path("manage/logs/", views.admin_log_list_view, name="admin_log_list"),
    path(
        "manage/logs/<int:pk>/approve/",
        views.admin_log_approve_view,
        name="admin_log_approve",
    ),
]
