from django.urls import path

from . import views

urlpatterns = [
    path("manage/reports/", views.report_view, name="reports"),
    path("manage/reports/export/", views.report_export_view, name="report_export"),
]
