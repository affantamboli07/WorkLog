from django import forms

from apps.accounts.forms import StyledFormMixin
from apps.accounts.models import User

from .models import Project, ProjectPhase


class ProjectForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Project
        fields = [
            "name",
            "category",
            "status",
            "priority",
            "description",
            "lead",
            "members",
            "start_date",
            "target_date",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "e.g. Employee Management System"}),
            "description": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": "Brief overview, scope, and key deliverables...",
                }
            ),
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "target_date": forms.DateInput(attrs={"type": "date"}),
            "members": forms.SelectMultiple(attrs={"size": 5}),
        }

    RESTRICTED_MANAGEMENT_FIELDS = (
        "name",
        "category",
        "status",
        "priority",
        "description",
        "start_date",
        "target_date",
        "lead",
        "members",
    )

    def __init__(self, *args, restrict_management: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        active_users = User.objects.filter(is_active=True).order_by(
            "first_name", "last_name", "email"
        )
        self.fields["lead"].queryset = active_users
        self.fields["lead"].required = False
        self.fields["lead"].empty_label = "— Unassigned —"
        self.fields["members"].queryset = active_users
        self.fields["members"].required = False
        self.restrict_management = restrict_management
        if restrict_management:
            for field_name in self.RESTRICTED_MANAGEMENT_FIELDS:
                self.fields[field_name].disabled = True
        self._apply_bootstrap_classes()


class ProjectPhaseForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = ProjectPhase
        fields = ["name", "status", "start_date", "due_date", "description"]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "e.g. Phase 1 — Core Auth & Models"}),
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "due_date": forms.DateInput(attrs={"type": "date"}),
            "description": forms.TextInput(attrs={"placeholder": "Optional milestone notes..."}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["description"].required = False
        self._apply_bootstrap_classes()
