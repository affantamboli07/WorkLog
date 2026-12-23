"""Root URL configuration for WorkLog."""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("", include("apps.dashboard.urls")),
    path("", include("apps.accounts.urls")),
    path("", include("apps.logs.urls")),
    path("", include("apps.reports.urls")),
    path("", include("apps.projects.urls")),
    path("django-admin/", admin.site.urls),
]
