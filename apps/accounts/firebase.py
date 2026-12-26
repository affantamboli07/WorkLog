"""Firebase verification and the central People identity handshake."""

import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import firebase_admin
from django.conf import settings
from django.core.exceptions import PermissionDenied
from firebase_admin import auth, credentials


class IdentityUnavailable(Exception):
    pass


def firebase_app():
    if not settings.FIREBASE_PROJECT_ID or settings.FIREBASE_AUTH_EMULATOR_HOST:
        raise IdentityUnavailable("Configure Firebase and backend credentials.")
    try:
        return firebase_admin.get_app("worklog")
    except ValueError:
        try:
            credential = None
            if settings.FIREBASE_SERVICE_ACCOUNT_JSON:
                credential = credentials.Certificate(
                    json.loads(settings.FIREBASE_SERVICE_ACCOUNT_JSON)
                )
            return firebase_admin.initialize_app(
                credential, {"projectId": settings.FIREBASE_PROJECT_ID}, name="worklog"
            )
        except Exception as error:
            raise IdentityUnavailable("Firebase verification is unavailable.") from error


def verify_token(token):
    try:
        claims = auth.verify_id_token(token, app=firebase_app(), check_revoked=True)
    except IdentityUnavailable:
        raise
    except (
        auth.InvalidIdTokenError,
        auth.RevokedIdTokenError,
        auth.UserDisabledError,
        auth.UserNotFoundError,
        ValueError,
    ) as error:
        raise PermissionDenied("Invalid or expired Google sign-in.") from error
    except Exception as error:
        raise IdentityUnavailable("Firebase verification is unavailable.") from error
    if (
        claims.get("iss") != f"https://securetoken.google.com/{settings.FIREBASE_PROJECT_ID}"
        or claims.get("aud") != settings.FIREBASE_PROJECT_ID
        or claims.get("email_verified") is not True
        or claims.get("firebase", {}).get("sign_in_provider") != "google.com"
        or not claims.get("sub")
        or not claims.get("email")
        or not isinstance(claims.get("auth_time"), int)
    ):
        raise PermissionDenied("Use a verified Google account.")
    return claims


def link_central_identity(token):
    if not settings.SUPABASE_URL or not settings.SUPABASE_PUBLISHABLE_KEY:
        raise IdentityUnavailable("Central identity integration is not configured.")
    request = Request(
        settings.SUPABASE_URL.rstrip("/") + "/rest/v1/rpc/ems_session",
        data=b"{}",
        method="POST",
        headers={
            "apikey": settings.SUPABASE_PUBLISHABLE_KEY,
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urlopen(request, timeout=10) as response:
            result = json.load(response)
    except HTTPError as error:
        if error.code in (400, 401, 403):
            raise PermissionDenied("Ask your LMS administrator to enable EMS access.") from error
        raise IdentityUnavailable("Central identity service is unavailable.") from error
    except (URLError, TimeoutError, ValueError) as error:
        raise IdentityUnavailable("Central identity service is unavailable.") from error
    if not isinstance(result, dict):
        raise IdentityUnavailable("Invalid central identity response.")
    return result


def firebase_session_valid(uid, email, auth_time):
    try:
        user = auth.get_user(uid, app=firebase_app())
        return (
            not user.disabled
            and user.email_verified
            and (user.email or "").lower() == email.lower()
            and auth_time * 1000 >= user.tokens_valid_after_timestamp
        )
    except (auth.UserNotFoundError, auth.UserDisabledError):
        return False
    except Exception as error:
        raise IdentityUnavailable("Firebase verification is unavailable.") from error
