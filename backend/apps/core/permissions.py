from rest_framework.permissions import BasePermission


def require(*codes: str):
    """Фабрика DRF-permission: пользователь должен иметь все перечисленные разрешения."""

    class _Perm(BasePermission):
        message = "Недостаточно прав."

        def has_permission(self, request, view):
            user = request.user
            return bool(user and user.is_authenticated and all(user.has_code(c) for c in codes))

    _Perm.__name__ = "Require_" + "_".join(c.replace(".", "_") for c in codes)
    return _Perm
