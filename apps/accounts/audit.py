from django.http import HttpRequest

from .models import AuditLog


def get_client_ip(request: HttpRequest | None) -> str | None:
    if request is None:
        return None
    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if x_forwarded_for:
        return x_forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def log_audit(
    request_or_user,
    action: str,
    model_name: str,
    object_id: str | int = "",
    detail: str = "",
) -> AuditLog:
    user = None
    ip_address = None

    if isinstance(request_or_user, HttpRequest):
        if getattr(request_or_user, "user", None) and request_or_user.user.is_authenticated:
            user = request_or_user.user
        ip_address = get_client_ip(request_or_user)
    elif getattr(request_or_user, "is_authenticated", False):
        user = request_or_user

    return AuditLog.objects.create(
        user=user,
        action=action,
        model_name=model_name,
        object_id=str(object_id) if object_id != "" else "",
        detail=detail,
        ip_address=ip_address,
    )

