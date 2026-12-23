from django.urls import path

from . import views

urlpatterns = [
    path("projects/", views.project_list_view, name="project_list"),
    path("projects/add/", views.project_create_view, name="project_create"),
    path("projects/<int:pk>/", views.project_detail_view, name="project_detail"),
    path("projects/<int:pk>/edit/", views.project_edit_view, name="project_edit"),
    path("projects/<int:pk>/delete/", views.project_delete_view, name="project_delete"),
    path("projects/<int:pk>/phases/add/", views.phase_create_view, name="phase_create"),
    path(
        "projects/<int:pk>/phases/<int:phase_pk>/edit/",
        views.phase_edit_view,
        name="phase_edit",
    ),
    path(
        "projects/<int:pk>/phases/<int:phase_pk>/status/",
        views.phase_status_view,
        name="phase_status",
    ),
    path(
        "projects/<int:pk>/phases/<int:phase_pk>/delete/",
        views.phase_delete_view,
        name="phase_delete",
    ),
    # Project To-Do Board (Project -> Phases -> Tasks -> Subtasks)
    path(
        "todos/projects/<int:pk>/",
        views.todo_project_board_view,
        name="todo_project_board",
    ),
    path(
        "todos/projects/<int:pk>/phases/<int:phase_pk>/tasks/add/",
        views.phase_task_add_view,
        name="phase_task_add",
    ),
    path(
        "todos/projects/<int:pk>/tasks/<int:task_pk>/toggle/",
        views.phase_task_toggle_view,
        name="phase_task_toggle",
    ),
    path(
        "todos/projects/<int:pk>/tasks/<int:task_pk>/delete/",
        views.phase_task_delete_view,
        name="phase_task_delete",
    ),
    path(
        "todos/projects/<int:pk>/tasks/<int:task_pk>/move/",
        views.phase_task_move_view,
        name="phase_task_move",
    ),
    path(
        "todos/projects/<int:pk>/phases/<int:phase_pk>/tasks/shuffle/",
        views.phase_task_shuffle_view,
        name="phase_task_shuffle",
    ),
    path(
        "todos/projects/<int:pk>/tasks/<int:task_pk>/subtasks/add/",
        views.phase_subtask_add_view,
        name="phase_subtask_add",
    ),
    path(
        "todos/projects/<int:pk>/subtasks/<int:subtask_pk>/toggle/",
        views.phase_subtask_toggle_view,
        name="phase_subtask_toggle",
    ),
    path(
        "todos/projects/<int:pk>/subtasks/<int:subtask_pk>/delete/",
        views.phase_subtask_delete_view,
        name="phase_subtask_delete",
    ),
    path(
        "todos/projects/<int:pk>/subtasks/<int:subtask_pk>/move/",
        views.phase_subtask_move_view,
        name="phase_subtask_move",
    ),
    path(
        "todos/projects/<int:pk>/tasks/<int:task_pk>/subtasks/shuffle/",
        views.phase_subtask_shuffle_view,
        name="phase_subtask_shuffle",
    ),
    path(
        "todos/projects/<int:pk>/phases/<int:phase_pk>/rename/",
        views.phase_rename_view,
        name="phase_rename",
    ),
    path(
        "todos/projects/<int:pk>/tasks/<int:task_pk>/rename/",
        views.phase_task_rename_view,
        name="phase_task_rename",
    ),
    path(
        "todos/projects/<int:pk>/subtasks/<int:subtask_pk>/rename/",
        views.phase_subtask_rename_view,
        name="phase_subtask_rename",
    ),
]
