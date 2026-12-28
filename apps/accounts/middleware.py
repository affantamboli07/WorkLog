import time

from django.conf import settings
from django.contrib.auth import logout
from django.http import HttpResponse
from django.shortcuts import redirect

from .firebase import IdentityUnavailable, firebase_session_valid


class FirebaseSessionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        if not user.is_authenticated and request.session.get("firebase_uid"):
            logout(request)
        if user.is_authenticated:
            uid = request.session.get("firebase_uid")
            email = request.session.get("firebase_email")
            auth_time = request.session.get("firebase_auth_time")
            valid = (
                user.is_active
                and user.person_id is not None
                and request.session.get("person_id") == str(user.person_id)
                and uid
                and uid == user.firebase_uid
                and email == user.email.lower()
                and isinstance(auth_time, int)
            )
            if valid:
                recheck_seconds = getattr(settings, "FIREBASE_SESSION_RECHECK_SECONDS", 0)
                now = int(time.time())
                last_checked = request.session.get("firebase_last_checked")
                needs_remote_check = (
                    recheck_seconds <= 0
                    or not isinstance(last_checked, int)
                    or (now - last_checked) >= recheck_seconds
                )
                if needs_remote_check:
                    try:
                        valid = firebase_session_valid(uid, email, auth_time)
                    except IdentityUnavailable:
                        return HttpResponse(
                            "Sign-in verification is temporarily unavailable.", status=503
                        )
                    if valid:
                        request.session["firebase_last_checked"] = now
            if not valid:
                logout(request)
                return redirect("login")
        return self.get_response(request)
