from django.contrib import admin

from .models import AuditLog, DailyLog, TodoItem


@admin.register(DailyLog)
class DailyLogAdmin(admin.ModelAdmin):
    list_display = ["work_date", "employee", "title", "hours_spent", "status", "approved_by"]
    list_filter = ["status", "work_date", "employee__department"]
    search_fields = [
        "title",
        "description",
        "blocker",
        "employee__email",
        "employee__first_name",
        "employee__last_name",
    ]
    date_hierarchy = "work_date"
    raw_id_fields = ["employee", "approved_by"]


@admin.register(TodoItem)
class TodoItemAdmin(admin.ModelAdmin):
    list_display = ["work_date", "employee", "title", "is_completed"]
    list_filter = ["is_completed", "work_date"]
    search_fields = ["title", "employee__email", "employee__first_name", "employee__last_name"]
    raw_id_fields = ["employee"]


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ["timestamp", "actor", "action", "entity", "entity_id"]
    list_filter = ["action", "entity", "timestamp"]
    search_fields = ["actor__email", "action", "entity"]
    readonly_fields = ["timestamp", "actor", "action", "entity", "entity_id", "before", "after"]
    date_hierarchy = "timestamp"

    def has_add_permission(self, request) -> bool:
        return False

    def has_change_permission(self, request, obj=None) -> bool:
        return False

    def has_delete_permission(self, request, obj=None) -> bool:
        return False
