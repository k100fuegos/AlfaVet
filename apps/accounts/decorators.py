from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.shortcuts import render


def role_required(*allowed_roles: str):
    """Restringe el acceso a usuarios autenticados cuyo rol esté permitido (o superuser)."""

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())

            if request.user.is_superuser or request.user.role in allowed_roles:
                return view_func(request, *args, **kwargs)

            return render(
                request,
                "403.html",
                {"required_roles": allowed_roles},
                status=403,
            )

        return _wrapped_view

    return decorator

