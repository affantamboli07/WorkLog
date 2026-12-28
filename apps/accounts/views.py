import json
import time
from uuid import UUID

from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST, require_safe
from django.views.generic import TemplateView

from .decorators import admin_required, role_required
from .firebase import IdentityUnavailable, link_central_identity, verify_token
from .identity import get_active_account
from .models import User


class WorkLogLoginView(TemplateView):
    template_name = "accounts/login.html"
    http_method_names = ["get", "head", "options"]

    def get(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("home")
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        config = {
            "apiKey": settings.FIREBASE_API_KEY,
            "authDomain": settings.FIREBASE_AUTH_DOMAIN,
            "projectId": settings.FIREBASE_PROJECT_ID,
            "appId": settings.FIREBASE_APP_ID,
        }
        context.update(
            firebase_config=config,
            firebase_enabled=all(config.values()),
            next=self.request.GET.get("next", ""),
        )
        return context


@require_POST
def google_login_view(request):
    try:
        payload = json.loads(request.body)
        if not isinstance(payload, dict) or not isinstance(payload.get("id_token"), str):
            raise ValueError
        token = payload["id_token"].strip()
        if not token:
            raise ValueError
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"error": "A Google sign-in token is required."}, status=400)
    try:
        claims = verify_token(token)
        central = link_central_identity(token)
    except PermissionDenied:
        return JsonResponse(
            {"error": "Your Google account is not approved for EMS access."}, status=403
        )
    except IdentityUnavailable:
        return JsonResponse(
            {"error": "Sign-in verification is temporarily unavailable."}, status=503
        )

    # No account creation or email-based fallback here. The central RPC owns binding.
    role = central.get("role")
    if role not in ("employee", "intern"):
        return JsonResponse(
            {"error": "A linked employee/intern account is required. Contact your administrator."},
            status=403,
        )
    account = get_active_account(claims["sub"])
    try:
        same_person = account is not None and UUID(str(account["person_id"])) == UUID(
            str(central.get("person_id"))
        )
    except (ValueError, TypeError, AttributeError):
        same_person = False
    if (
        not same_person
        or account["role"] != role.upper()
        or account["email"].lower() != claims["email"].lower()
    ):
        return JsonResponse({"error": "No active, synchronized account is available."}, status=403)
    try:
        user = User.objects.get(
            pk=account["id"],
            is_active=True,
            firebase_uid=claims["sub"],
            person_id=account["person_id"],
        )
    except User.DoesNotExist:
        return JsonResponse({"error": "Your account access changed. Sign in again."}, status=403)
    login(request, user, backend="apps.accounts.backends.FirebaseSessionBackend")
    request.session["firebase_uid"] = claims["sub"]
    request.session["person_id"] = str(user.person_id)
    request.session["firebase_email"] = claims["email"].lower()
    request.session["firebase_auth_time"] = claims["auth_time"]
    request.session["firebase_last_checked"] = int(time.time())
    next_url = payload.get("next", "")
    if not isinstance(next_url, str) or not url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        next_url = reverse("home")
    return JsonResponse({"ok": True, "redirect_url": next_url or reverse("home")})


class WorkLogLogoutView(auth_views.LogoutView):
    next_page = reverse_lazy("login")


@login_required
def lms_managed_view(request, **kwargs):
    return HttpResponseForbidden(
        "Accounts, profile details, roles and access are managed in LMS People."
    )


@login_required
@require_safe
def profile_view(request):
    return render(
        request,
        "accounts/profile.html",
        {"assigned_interns": User.objects.filter(mentor=request.user, role="INTERN")},
    )


@admin_required
@require_safe
def user_list_view(request):
    qs = (
        User.objects.filter(person_id__isnull=False)
        .select_related("mentor")
        .order_by("person_code")
    )
    return render(
        request,
        "accounts/user_list.html",
        {"page_obj": Paginator(qs, 20).get_page(request.GET.get("page"))},
    )


@role_required(User.Role.EMPLOYEE)
@require_safe
def employee_intern_list_view(request):
    qs = User.objects.filter(
        person_id__isnull=False, role="INTERN", mentor=request.user
    ).select_related("mentor")
    return render(request, "accounts/employee_intern_list.html", {"interns": qs})
