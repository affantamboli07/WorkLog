from django import forms
from django.utils import timezone

from apps.accounts.forms import StyledFormMixin

from .models import DailyLog, TodoItem


class DailyLogForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = DailyLog
        fields = ["work_date", "title", "description", "blocker", "hours_spent"]
        widgets = {
            "work_date": forms.DateInput(attrs={"type": "date"}),
            "title": forms.TextInput(attrs={"placeholder": "Short summary of today's work"}),
            "description": forms.Textarea(
                attrs={
                    "rows": 5,
                    "placeholder": "Tasks completed, details, notes...",
                }
            ),
            "blocker": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": "Optional — any errors, issues, or blockers faced during work...",
                }
            ),
            "hours_spent": forms.TextInput(
                attrs={
                    "inputmode": "decimal",
                    "placeholder": "8.0",
                    "autocomplete": "off",
                }
            ),
        }

    def __init__(self, *args, employee=None, **kwargs):
        self.employee = employee
        super().__init__(*args, **kwargs)
        today = timezone.localdate()
        self.fields["work_date"].widget.attrs["max"] = today.isoformat()
        self.fields["blocker"].required = False
        self.fields["blocker"].label = "Blocker / Errors (optional)"
        if not self.instance.pk and "work_date" not in self.initial:
            self.initial["work_date"] = today
        self._apply_bootstrap_classes()

    def clean_work_date(self):
        work_date = self.cleaned_data.get("work_date")
        if work_date and work_date > timezone.localdate():
            raise forms.ValidationError("Work date cannot be in the future.")

        if work_date and self.employee is not None:
            qs = DailyLog.objects.filter(employee=self.employee, work_date=work_date)
            if self.instance and self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise forms.ValidationError("You already have a work log entry for this date.")
        return work_date


class TodoItemForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = TodoItem
        fields = ["title"]
        widgets = {
            "title": forms.TextInput(
                attrs={"placeholder": "Add a task to your to-do list..."}
            )
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()
