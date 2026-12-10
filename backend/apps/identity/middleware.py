from django.http import JsonResponse

from .mfa import needs_mfa_setup

ALLOWED_PREFIXES = ("/api/v1/auth/", "/api/v1/schema/", "/api/v1/docs/")


class MfaEnforcementMiddleware:
    """Собственник без настроенного второго фактора получает доступ только к настройке MFA."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        if path.startswith("/api/v1/") and not path.startswith(ALLOWED_PREFIXES):
            user = getattr(request, "user", None)
            if user is not None and needs_mfa_setup(user):
                return JsonResponse(
                    {
                        "code": "mfa_setup_required",
                        "message": "Настройте двухфакторный вход.",
                        "field_errors": {},
                        "request_id": getattr(request, "request_id", None),
                    },
                    status=403,
                )
        return self.get_response(request)
