from django.urls import path

from . import views

urlpatterns = [
    path("login/", views.WorkLogLoginView.as_view(), name="login"),
    path("google-login/", views.google_login_view, name="google_login"),
    path("logout/", views.WorkLogLogoutView.as_view(), name="logout"),
    path("profile/", views.profile_view, name="profile"),
    path(
        "profile/password/",
        views.WorkLogPasswordChangeView.as_view(),
        name="password_change",
    ),
    path("manage/users/", views.user_list_view, name="user_list"),
    path("manage/users/add/", views.user_create_view, name="user_create"),
    path("manage/users/<int:pk>/edit/", views.user_edit_view, name="user_edit"),
    path(
        "manage/users/<int:pk>/toggle-active/",
        views.user_toggle_active_view,
        name="user_toggle_active",
    ),
    path(
        "manage/users/<int:pk>/delete/",
        views.user_delete_view,
        name="user_delete",
    ),
    path(
        "manage/users/<int:pk>/reset-password/",
        views.user_reset_password_view,
        name="user_reset_password",
    ),
    # Employee intern management panel
    path("interns/", views.employee_intern_list_view, name="employee_intern_list"),
    path("interns/add/", views.employee_intern_create_view, name="employee_intern_create"),
    path(
        "interns/<int:pk>/reset-password/",
        views.employee_intern_reset_password_view,
        name="employee_intern_reset_password",
    ),
]
