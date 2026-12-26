from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    ordering = ["email"]
    list_display = [
        "person_code",
        "email",
        "first_name",
        "last_name",
        "role",
        "department",
        "mentor",
        "is_active",
    ]
    list_filter = ["role", "is_active", "is_staff", "department"]
    search_fields = ["person_code", "full_name", "email", "first_name", "last_name", "department", "designation"]
    readonly_fields = [
        "person_id",
        "person_code",
        "full_name",
        "firebase_uid",
        "phone",
        "joining_date",
        "ending_date",
    ]

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Personal info", {"fields": ("first_name", "last_name", "department", "designation")}),
        (
            "Centrally Synced Identity (Read-Only)",
            {
                "fields": (
                    "person_id",
                    "person_code",
                    "full_name",
                    "firebase_uid",
                    "phone",
                    "joining_date",
                    "ending_date",
                )
            },
        ),
        ("WorkLog Role", {"fields": ("role", "mentor", "must_change_password")}),
        (
            "Permissions",
            {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")},
        ),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "first_name",
                    "last_name",
                    "role",
                    "mentor",
                    "password1",
                    "password2",
                ),
            },
        ),
    )
