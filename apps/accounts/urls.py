from django.urls import path

from . import views

urlpatterns = [
    path("login/", views.WorkLogLoginView.as_view(), name="login"),
    path("google-login/", views.google_login_view, name="google_login"),
    path("logout/", views.WorkLogLogoutView.as_view(), name="logout"),
    path("profile/", views.profile_view, name="profile"),
    path("manage/users/", views.user_list_view, name="user_list"),
    path("interns/", views.employee_intern_list_view, name="employee_intern_list"),
    # Keep old links resolvable, but deny every account/password mutation server-side.
    path("profile/password/", views.lms_managed_view, name="password_change"),
    path("manage/users/add/", views.lms_managed_view, name="user_create"),
    path("manage/users/<int:pk>/edit/", views.lms_managed_view, name="user_edit"),
    path("manage/users/<int:pk>/toggle-active/", views.lms_managed_view, name="user_toggle_active"),
    path("manage/users/<int:pk>/delete/", views.lms_managed_view, name="user_delete"),
    path(
        "manage/users/<int:pk>/reset-password/", views.lms_managed_view, name="user_reset_password"
    ),
    path("interns/add/", views.lms_managed_view, name="employee_intern_create"),
    path(
        "interns/<int:pk>/reset-password/",
        views.lms_managed_view,
        name="employee_intern_reset_password",
    ),
]
