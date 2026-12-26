from functools import wraps

from django.conf import settings
from django.shortcuts import redirect, render
from django.urls import reverse


def role_required(*allowed_roles):
    """
    Decorator to restrict a view to users with one of the specified roles.

    Usage:
        @role_required(User.Role.ADMIN)
        def my_view(request):
            ...

    - Unauthenticated users are redirected to the login page.
    - Authenticated users without the required role receive HTTP 403.
    """

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                login_url = reverse(settings.LOGIN_URL)
                return redirect(f'{login_url}?next={request.path}')

            if request.user.role not in allowed_roles:
                return render(
                    request,
                    '403.html',
                    {'allowed_roles': allowed_roles},
                    status=403,
                )

            return view_func(request, *args, **kwargs)

        return _wrapped_view

    return decorator
