from django.http import HttpResponse
from rest_framework.decorators import api_view, parser_classes
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.core.exceptions import BusinessRuleError

from . import services

MAX_BYTES = 10 * 1024 * 1024


def _check(request):
    if not request.user.has_code("admin.settings"):
        raise BusinessRuleError("Перенос данных доступен собственникам.", code="forbidden")


def _file(request):
    f = request.FILES.get("file")
    if not f:
        raise BusinessRuleError("Выберите файл CSV или XLSX.", field_errors={"file": ["Обязательно."]})
    if f.size > MAX_BYTES:
        raise BusinessRuleError("Файл больше 10 МБ.")
    if not f.name.lower().endswith((".csv", ".xlsx", ".xlsm", ".txt")):
        raise BusinessRuleError("Поддерживаются файлы CSV и XLSX.")
    return f.name, f.read()


@api_view(["GET"])
def kinds(request):
    _check(request)
    return Response(services.describe())


@api_view(["GET"])
def template(request, kind):
    _check(request)
    k = services.get_kind(kind)
    resp = HttpResponse(
        services.template(kind), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    resp["Content-Disposition"] = f'attachment; filename="xps-import-{k.code}.xlsx"'
    return resp


@api_view(["POST"])
@parser_classes([MultiPartParser])
def preview(request, kind):
    _check(request)
    name, content = _file(request)
    return Response(services.public(services.preview(request.user.organization, kind, name, content)))


@api_view(["POST"])
@parser_classes([MultiPartParser])
def confirm(request, kind):
    from apps.audit.services import record

    _check(request)
    name, content = _file(request)
    org = request.user.organization
    result = services.confirm(org, request.user, kind, name, content)
    org.organization_id = org.pk
    record(request, org, "import", after={"kind": kind, "file": name, **result})
    return Response(result)
