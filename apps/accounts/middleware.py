from django.contrib import messages
from django.shortcuts import redirect
from django.urls import reverse


class ForcePasswordChangeMiddleware:
    """Redirect authenticated users with must_change_password=True to the password change page."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user and user.is_authenticated and getattr(user, "must_change_password", False):
            allowed_paths = {
                reverse("password_change"),
                reverse("logout"),
            }
            path = request.path
            if path not in allowed_paths and not path.startswith("/static/"):
                messages.warning(
                    request,
                    "Please change your temporary password before continuing.",
                )
                return redirect("password_change")
        return self.get_response(request)
