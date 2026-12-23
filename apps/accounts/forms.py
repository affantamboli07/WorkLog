from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm

from .models import User, generate_temp_password


class StyledFormMixin:
    """Apply Bootstrap 5 classes to form widgets."""

    def _apply_bootstrap_classes(self) -> None:
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs.setdefault("class", "form-check-input")
            elif isinstance(widget, forms.Select):
                widget.attrs.setdefault("class", "form-select")
            else:
                widget.attrs.setdefault("class", "form-control")


class WorkLogAuthenticationForm(StyledFormMixin, AuthenticationForm):
    username = forms.EmailField(
        label="Email",
        widget=forms.EmailInput(attrs={"autofocus": True, "placeholder": "you@company.com"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password"].widget.attrs.setdefault("placeholder", "Enter your password")
        self._apply_bootstrap_classes()


class ProfileForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ["first_name", "last_name", "department", "designation"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()


class WorkLogPasswordChangeForm(StyledFormMixin, PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()


class AdminUserCreateForm(StyledFormMixin, forms.ModelForm):
    password = forms.CharField(
        label="Temporary Password (optional — leave blank to auto-generate)",
        required=False,
        widget=forms.PasswordInput(
            attrs={"placeholder": "Leave blank to auto-generate <user>@1234"}
        ),
        min_length=6,
    )

    class Meta:
        model = User
        fields = [
            "email",
            "first_name",
            "last_name",
            "role",
            "department",
            "designation",
            "mentor",
            "is_active",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["mentor"].queryset = User.objects.filter(
            is_active=True,
            role__in=[User.Role.ADMIN, User.Role.EMPLOYEE],
        )
        self.fields["mentor"].required = False
        self.fields["mentor"].empty_label = "— None —"
        self._apply_bootstrap_classes()
        self.generated_password: str = ""

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get("role")
        if role != User.Role.INTERN:
            cleaned["mentor"] = None
        return cleaned

    def save(self, commit: bool = True) -> User:
        user = super().save(commit=False)
        raw_password = (self.cleaned_data.get("password") or "").strip()
        if not raw_password:
            raw_password = generate_temp_password(user.email)
        self.generated_password = raw_password
        user.set_password(raw_password)
        user.must_change_password = True
        if commit:
            user.save()
        return user


class AdminUserEditForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = [
            "email",
            "first_name",
            "last_name",
            "role",
            "department",
            "designation",
            "mentor",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        qs = User.objects.filter(
            is_active=True,
            role__in=[User.Role.ADMIN, User.Role.EMPLOYEE],
        )
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        self.fields["mentor"].queryset = qs
        self.fields["mentor"].required = False
        self.fields["mentor"].empty_label = "— None —"
        self._apply_bootstrap_classes()

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get("role")
        if role != User.Role.INTERN:
            cleaned["mentor"] = None
        return cleaned


class ResetPasswordForm(StyledFormMixin, forms.Form):
    new_password = forms.CharField(
        label="New Temporary Password (optional — leave blank to auto-generate)",
        required=False,
        min_length=6,
        widget=forms.PasswordInput(
            attrs={"placeholder": "Leave blank to auto-generate <user>@1234"}
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()


class EmployeeInternCreateForm(StyledFormMixin, forms.ModelForm):
    password = forms.CharField(
        label="Temporary Password (optional — leave blank to auto-generate)",
        required=False,
        min_length=6,
        widget=forms.PasswordInput(
            attrs={"placeholder": "Leave blank to auto-generate <user>@1234"}
        ),
    )

    class Meta:
        model = User
        fields = ["email", "first_name", "last_name", "department", "designation"]

    def __init__(self, *args, mentor: User | None = None, **kwargs):
        self.mentor = mentor
        super().__init__(*args, **kwargs)
        self._apply_bootstrap_classes()
        self.generated_password: str = ""

    def save(self, commit: bool = True) -> User:
        user = super().save(commit=False)
        user.role = User.Role.INTERN
        user.mentor = self.mentor
        user.is_active = True
        user.must_change_password = True
        raw_password = (self.cleaned_data.get("password") or "").strip()
        if not raw_password:
            raw_password = generate_temp_password(user.email)
        self.generated_password = raw_password
        user.set_password(raw_password)
        if commit:
            user.save()
        return user
