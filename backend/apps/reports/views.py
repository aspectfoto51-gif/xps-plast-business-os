from datetime import date, timedelta

from django.http import HttpResponse
from django.utils.dateparse import parse_date
from rest_framework.decorators import api_view
from rest_framework.response import Response

from apps.core.exceptions import BusinessRuleError

from .services import analytics, to_csv, weekly_summary

SECTION_PERM = {
    "sales": "sales.view",
    "production": "production.view",
    "procurement": "procurement.view",
    "finance": "finance.view",
    "strategy": "strategy.view",
}


@api_view(["GET"])
def weekly(request):
    end = parse_date(request.query_params.get("end") or "") or date.today()
    data = weekly_summary(request.user, end)
    data.pop("text")
    return Response(data)


@api_view(["GET"])
def analytics_view(request, section: str):
    perm = SECTION_PERM.get(section)
    if perm is None or not request.user.has_code(perm):
        raise BusinessRuleError("Недостаточно прав.", code="forbidden")
    end = parse_date(request.query_params.get("end") or "") or date.today()
    start = parse_date(request.query_params.get("start") or "") or (end - timedelta(days=365)).replace(day=1)
    data = analytics(request.user, section, start, end)
    if request.query_params.get("export") == "csv":
        resp = HttpResponse(to_csv(data["months"]), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="{section}-{start}-{end}.csv"'
        return resp
    return Response(data)
