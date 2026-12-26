import json
import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token

from apps.logs.audit import record_audit

from .decorators import admin_required, role_required
from .forms import (
    AdminUserCreateForm,
    AdminUserEditForm,
    EmployeeInternCreateForm,
    ProfileForm,
    ResetPasswordForm,
    WorkLogAuthenticationForm,
    WorkLogPasswordChangeForm,
)
from .identity import get_active_account
from .models import User, generate_temp_password

logger = logging.getLogger(__name__)


def _get_firebase_web_config() -> dict[str, str]:
    return {
        "apiKey": settings.FIREBASE_API_KEY,
        "authDomain": settings.FIREBASE_AUTH_DOMAIN,
        "projectId": settings.FIREBASE_PROJECT_ID,
        "appId": settings.FIREBASE_APP_ID,
    }


def _verify_firebase_id_token(raw_token: str) -> dict:
    """Verify a Firebase Auth ID token against Google's public signing keys."""
    return google_id_token.verify_firebase_token(
        raw_token,
        google_requests.Request(),
        audience=settings.FIREBASE_PROJECT_ID,
        clock_skew_in_seconds=60,
    )


class WorkLogLoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = WorkLogAuthenticationForm
    redirect_authenticated_user = True

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        firebase_config = _get_firebase_web_config()
        context["firebase_config"] = firebase_config
        context["firebase_enabled"] = all(firebase_config.values())
        return context


@require_POST
def google_login_view(request: HttpRequest) -> JsonResponse:
    """Authenticate an active, centrally-synced user strictly by server-verified Firebase UID."""
    if not settings.FIREBASE_PROJECT_ID:
        return JsonResponse(
            {"error": "Google Sign-In is not configured on this server."},
            status=503,
        )

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"error": "Invalid request payload."}, status=400)

    raw_token = (payload.get("id_token") or "").strip()
    if not raw_token:
        return JsonResponse({"error": "Missing Google sign-in token."}, status=400)

    try:
        claims = _verify_firebase_id_token(raw_token)
    except Exception as exc:
        logger.warning("Firebase ID token verification failed: %s", exc)
        detail = f" ({exc})" if settings.DEBUG else ""
        return JsonResponse(
            {"error": f"Invalid or expired Google sign-in token.{detail}"},
            status=401,
        )

    # Always read the UID from the server-verified token, never from the browser payload.
    firebase_uid = (
        claims.get("uid") or claims.get("user_id") or claims.get("sub") or ""
    ).strip()
    if not firebase_uid:
        return JsonResponse(
            {"error": "Verified Firebase token did not contain a valid user UID."},
            status=401,
        )

    account = get_active_account(firebase_uid)
    if account is None:
        return JsonResponse(
            {
                "error": (
                    "Your Google account is not linked to an active company profile. "
                    "Contact your administrator."
                )
            },
            status=403,
        )

    user = User.objects.get(pk=account["id"])
    if user.must_change_password:
        user.must_change_password = False
        user.save(update_fields=["must_change_password"])

    login(request, user, backend="django.contrib.auth.backends.ModelBackend")

    next_url = (payload.get("next") or "").strip()
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        redirect_url = next_url
    else:
        redirect_url = reverse("home")

    return JsonResponse({"ok": True, "redirect_url": redirect_url})


class WorkLogLogoutView(auth_views.LogoutView):
    next_page = reverse_lazy("login")


class WorkLogPasswordChangeView(auth_views.PasswordChangeView):
    template_name = "accounts/password_change.html"
    form_class = WorkLogPasswordChangeForm
    success_url = reverse_lazy("home")

    def form_valid(self, form):
        response = super().form_valid(form)
        user = self.request.user
        if user.must_change_password:
            user.must_change_password = False
            user.save(update_fields=["must_change_password"])
        record_audit(
            actor=user,
            action="password_changed",
            entity="User",
            entity_id=user.pk,
            before=None,
            after={"must_change_password": False},
        )
        messages.success(self.request, "Your password has been updated.")
        return response


@login_required
def profile_view(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        before_snapshot = request.user.to_audit_dict()
        form = ProfileForm(request.POST, instance=request.user)
        if form.is_valid():
            updated_user = form.save()
            record_audit(
                actor=request.user,
                action="profile_updated",
                entity="User",
                entity_id=updated_user.pk,
                before=before_snapshot,
                after=updated_user.to_audit_dict(),
            )
            messages.success(request, "Your profile has been updated.")
            return redirect("profile")
    else:
        form = ProfileForm(instance=request.user)

    assigned_interns = User.objects.filter(
        mentor=request.user,
        role=User.Role.INTERN,
    ).order_by("first_name", "last_name", "email")

    return render(
        request,
        "accounts/profile.html",
        {
            "form": form,
            "assigned_interns": assigned_interns,
        },
    )


@admin_required
def user_list_view(request: HttpRequest) -> HttpResponse:
    qs = (
        User.objects.select_related("mentor")
        .annotate(
            intern_count=Count("mentees", filter=Q(mentees__role=User.Role.INTERN))
        )
        .order_by("first_name", "last_name", "email")
    )

    role_filter = request.GET.get("role", "").strip()
    status_filter = request.GET.get("status", "").strip()
    search_query = request.GET.get("q", "").strip()

    if role_filter in User.Role.values:
        qs = qs.filter(role=role_filter)
    if status_filter == "active":
        qs = qs.filter(is_active=True)
    elif status_filter == "inactive":
        qs = qs.filter(is_active=False)
    if search_query:
        qs = qs.filter(
            Q(email__icontains=search_query)
            | Q(first_name__icontains=search_query)
            | Q(last_name__icontains=search_query)
            | Q(department__icontains=search_query)
            | Q(designation__icontains=search_query)
        )

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get("page"))
    one_time_credentials = request.session.pop("one_time_credentials", None)

    return render(
        request,
        "accounts/user_list.html",
        {
            "page_obj": page_obj,
            "role_choices": User.Role.choices,
            "role_filter": role_filter,
            "status_filter": status_filter,
            "search_query": search_query,
            "one_time_credentials": one_time_credentials,
        },
    )


@admin_required
def user_create_view(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        form = AdminUserCreateForm(request.POST)
        if form.is_valid():
            user = form.save()
            record_audit(
                actor=request.user,
                action="user_created",
                entity="User",
                entity_id=user.pk,
                before=None,
                after=user.to_audit_dict(),
            )
            request.session["one_time_credentials"] = {
                "title": "New User Credentials (shown once)",
                "user_id": user.login_id,
                "email": user.email,
                "password": form.generated_password,
            }
            messages.success(request, f"User {user.email} has been created.")
            return redirect("user_list")
    else:
        form = AdminUserCreateForm()

    return render(
        request,
        "accounts/user_form.html",
        {"form": form, "is_create": True},
    )


@admin_required
def user_edit_view(request: HttpRequest, pk: int) -> HttpResponse:
    target = get_object_or_404(User, pk=pk)

    if request.method == "POST":
        before_snapshot = target.to_audit_dict()
        form = AdminUserEditForm(request.POST, instance=target)
        if form.is_valid():
            updated = form.save()
            record_audit(
                actor=request.user,
                action="user_updated",
                entity="User",
                entity_id=updated.pk,
                before=before_snapshot,
                after=updated.to_audit_dict(),
            )
            messages.success(request, f"Updated user {target.email}.")
            return redirect("user_list")
    else:
        form = AdminUserEditForm(instance=target)

    return render(
        request,
        "accounts/user_form.html",
        {"form": form, "target_user": target, "is_create": False},
    )


@admin_required
@require_POST
def user_toggle_active_view(request: HttpRequest, pk: int) -> HttpResponse:
    target = get_object_or_404(User, pk=pk)

    if target.pk == request.user.pk:
        messages.error(request, "You cannot deactivate your own account.")
        return redirect("user_list")

    before_snapshot = target.to_audit_dict()
    target.is_active = not target.is_active
    target.save(update_fields=["is_active"])

    action = "user_activated" if target.is_active else "user_deactivated"
    record_audit(
        actor=request.user,
        action=action,
        entity="User",
        entity_id=target.pk,
        before=before_snapshot,
        after=target.to_audit_dict(),
    )

    state = "activated" if target.is_active else "deactivated"
    messages.success(request, f"User {target.email} has been {state}.")
    return redirect("user_list")


@admin_required
@require_POST
def user_delete_view(request: HttpRequest, pk: int) -> HttpResponse:
    target = get_object_or_404(User, pk=pk)

    if target.pk == request.user.pk:
        messages.error(request, "You cannot delete your own account.")
        return redirect("user_list")

    before_snapshot = target.to_audit_dict()
    target_id = target.pk
    target_email = target.email
    target.delete()

    record_audit(
        actor=request.user,
        action="user_deleted",
        entity="User",
        entity_id=target_id,
        before=before_snapshot,
        after=None,
    )
    messages.success(request, f"User {target_email} has been permanently deleted.")
    return redirect("user_list")


@admin_required
def user_reset_password_view(request: HttpRequest, pk: int) -> HttpResponse:
    target = get_object_or_404(User, pk=pk)

    if request.method == "POST":
        form = ResetPasswordForm(request.POST)
        if form.is_valid():
            raw_password = (form.cleaned_data.get("new_password") or "").strip()
            if not raw_password:
                raw_password = generate_temp_password(target.email)
            target.set_password(raw_password)
            target.must_change_password = True
            target.save(update_fields=["password", "must_change_password"])

            record_audit(
                actor=request.user,
                action="password_reset_by_admin",
                entity="User",
                entity_id=target.pk,
                before=None,
                after={"must_change_password": True},
            )
            request.session["one_time_credentials"] = {
                "title": "Temporary Password Reset (shown once)",
                "user_id": target.login_id,
                "email": target.email,
                "password": raw_password,
            }
            messages.success(
                request,
                f"Temporary password set for {target.email}. They must change it on next login.",
            )
            return redirect("user_list")
    else:
        form = ResetPasswordForm()

    return render(
        request,
        "accounts/reset_password.html",
        {
            "form": form,
            "target_user": target,
            "default_temp_password": generate_temp_password(target.email),
            "cancel_url": "user_list",
        },
    )


@role_required(User.Role.EMPLOYEE)
def employee_intern_list_view(request: HttpRequest) -> HttpResponse:
    scope = request.GET.get("scope", "mine").strip()
    qs = User.objects.select_related("mentor").filter(role=User.Role.INTERN)
    if scope != "all":
        qs = qs.filter(mentor=request.user)
        scope = "mine"

    one_time_credentials = request.session.pop("one_time_credentials", None)
    my_interns_count = User.objects.filter(
        role=User.Role.INTERN, mentor=request.user
    ).count()

    return render(
        request,
        "accounts/employee_intern_list.html",
        {
            "interns": qs,
            "scope": scope,
            "my_interns_count": my_interns_count,
            "one_time_credentials": one_time_credentials,
        },
    )


@role_required(User.Role.EMPLOYEE)
def employee_intern_create_view(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        form = EmployeeInternCreateForm(request.POST, mentor=request.user)
        if form.is_valid():
            intern = form.save()
            record_audit(
                actor=request.user,
                action="intern_created_by_employee",
                entity="User",
                entity_id=intern.pk,
                before=None,
                after=intern.to_audit_dict(),
            )
            request.session["one_time_credentials"] = {
                "title": "New Intern Credentials (shown once)",
                "user_id": intern.login_id,
                "email": intern.email,
                "password": form.generated_password,
            }
            messages.success(request, f"Intern {intern.email} created and assigned to you.")
            return redirect("employee_intern_list")
    else:
        form = EmployeeInternCreateForm(mentor=request.user)

    return render(
        request,
        "accounts/employee_intern_form.html",
        {"form": form},
    )


@role_required(User.Role.EMPLOYEE)
def employee_intern_reset_password_view(request: HttpRequest, pk: int) -> HttpResponse:
    target = get_object_or_404(User, pk=pk, role=User.Role.INTERN)

    if request.method == "POST":
        form = ResetPasswordForm(request.POST)
        if form.is_valid():
            raw_password = (form.cleaned_data.get("new_password") or "").strip()
            if not raw_password:
                raw_password = generate_temp_password(target.email)
            target.set_password(raw_password)
            target.must_change_password = True
            target.save(update_fields=["password", "must_change_password"])

            record_audit(
                actor=request.user,
                action="intern_password_reset_by_employee",
                entity="User",
                entity_id=target.pk,
                before=None,
                after={"must_change_password": True},
            )
            request.session["one_time_credentials"] = {
                "title": "Intern Temporary Password Reset (shown once)",
                "user_id": target.login_id,
                "email": target.email,
                "password": raw_password,
            }
            messages.success(
                request,
                f"Temporary password updated for intern {target.email}.",
            )
            return redirect("employee_intern_list")
    else:
        form = ResetPasswordForm()

    return render(
        request,
        "accounts/reset_password.html",
        {
            "form": form,
            "target_user": target,
            "default_temp_password": generate_temp_password(target.email),
            "cancel_url": "employee_intern_list",
        },
    )
