from django.contrib import admin

from .models import PhaseSubTask, PhaseTask, Project, ProjectPhase


class ProjectPhaseInline(admin.TabularInline):
    model = ProjectPhase
    extra = 0


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ["name", "category", "status", "priority", "lead", "target_date"]
    list_filter = ["category", "status", "priority"]
    search_fields = ["name", "description"]
    inlines = [ProjectPhaseInline]


@admin.register(PhaseTask)
class PhaseTaskAdmin(admin.ModelAdmin):
    list_display = ["title", "phase", "is_completed", "order"]
    list_filter = ["is_completed", "phase__project"]
    search_fields = ["title"]


@admin.register(PhaseSubTask)
class PhaseSubTaskAdmin(admin.ModelAdmin):
    list_display = ["title", "task", "is_completed", "order"]
    list_filter = ["is_completed"]
    search_fields = ["title"]
