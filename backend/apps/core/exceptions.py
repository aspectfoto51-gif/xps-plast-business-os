"""Единый формат ошибок API: {code, message, field_errors, request_id}."""

import logging

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger(__name__)


class BusinessRuleError(exceptions.APIException):
    """Нарушение бизнес-правила (недопустимый переход статуса, цикл зависимостей и т.п.)."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "business_rule"
    default_detail = "Действие недопустимо."

    def __init__(self, message: str, code: str = "business_rule", field_errors: dict | None = None):
        super().__init__(detail=message, code=code)
        self.code = code
        self.field_errors = field_errors or {}
        if code == "forbidden":
            self.status_code = status.HTTP_403_FORBIDDEN
        elif code == "not_found":
            self.status_code = status.HTTP_404_NOT_FOUND


class VersionConflict(exceptions.APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "version_conflict"
    default_detail = "Запись изменена другим пользователем. Обновите данные и повторите."


MESSAGES = {
    400: "Проверьте введённые данные.",
    401: "Войдите в систему.",
    403: "Недостаточно прав.",
    404: "Запись не найдена.",
    405: "Метод не поддерживается.",
    409: "Конфликт версий.",
    429: "Слишком много запросов. Попробуйте позже.",
}


def _flatten(detail):
    if isinstance(detail, list):
        return [str(d) for d in detail]
    if isinstance(detail, dict):
        return {k: _flatten(v) for k, v in detail.items()}
    return [str(detail)]


def api_exception_handler(exc, context):
    request = context.get("request")
    request_id = getattr(request, "request_id", None)

    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied()
    elif isinstance(exc, DjangoValidationError):
        exc = exceptions.ValidationError(exc.message_dict if hasattr(exc, "message_dict") else exc.messages)

    response = exception_handler(exc, context)
    if response is None:
        logger.exception("Необработанная ошибка", extra={"request_id": request_id})
        return Response(
            {
                "code": "internal_error",
                "message": "Внутренняя ошибка сервера.",
                "field_errors": {},
                "request_id": request_id,
            },
            status=500,
        )

    field_errors = {}
    if isinstance(exc, BusinessRuleError):
        code, message, field_errors = exc.code, str(exc.detail), exc.field_errors
    elif isinstance(exc, exceptions.ValidationError):
        code = "validation_error"
        detail = exc.detail
        if isinstance(detail, dict):
            field_errors = _flatten(detail)
            non_field = field_errors.pop("non_field_errors", None)
            message = non_field[0] if non_field else MESSAGES[400]
        else:
            message = _flatten(detail)[0]
    else:
        code = getattr(exc, "default_code", "error")
        detail = getattr(exc, "detail", "")
        message = str(detail) if isinstance(detail, str) else MESSAGES.get(response.status_code, "Ошибка.")

    response.data = {"code": code, "message": message, "field_errors": field_errors, "request_id": request_id}
    return response
