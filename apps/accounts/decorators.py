from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from .models import User


def role_required(*roles: str):
    """Require authentication and an effective role in `roles`, else return 403."""

    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if request.user.effective_role not in roles:
                raise PermissionDenied("You do not have permission to access this page.")
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator


def admin_required(view_func):
    """Allow only Admin users (role=ADMIN or is_superuser=True)."""
    return role_required(User.Role.ADMIN)(view_func)


def employee_required(view_func):
    """Allow only Employee or Intern users (non-admin)."""
    return role_required(User.Role.EMPLOYEE, User.Role.INTERN)(view_func)
