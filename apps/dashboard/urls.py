from django.urls import path

from . import views

urlpatterns = [
    path("", views.home_view, name="home"),
    path("manage/", views.admin_home_view, name="admin_home"),
]
