from datetime import date, timedelta
from decimal import Decimal

from django.utils.dateparse import parse_date
from rest_framework import serializers
from rest_framework.decorators import action, api_view
from rest_framework.response import Response

from apps.core.exceptions import BusinessRuleError
from apps.core.idempotency import idempotent
from apps.core.permissions import require
from apps.core.viewsets import OrgScopedViewSet

from . import services
from .models import Downtime, ProductionJob, Resource


class JobSerializer(serializers.ModelSerializer):
    order_number = serializers.CharField(source="order.number", read_only=True)
    customer_name = serializers.CharField(source="order.customer.name", read_only=True)
    order_due_date = serializers.DateField(source="order.due_date", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    responsible_name = serializers.CharField(source="responsible.display_name", default=None, read_only=True)
    items = serializers.SerializerMethodField()
    materials = serializers.SerializerMethodField()
    is_late = serializers.SerializerMethodField()

    class Meta:
        model = ProductionJob
        fields = [
            "id",
            "order",
            "order_number",
            "customer_name",
            "order_due_date",
            "order_version",
            "batch_no",
            "resource",
            "responsible",
            "responsible_name",
            "status",
            "status_label",
            "planned_start",
            "planned_end",
            "actual_start",
            "actual_end",
            "planned_area_m2",
            "required_hours",
            "good_output_m2",
            "scrap_m2",
            "scrap_reason",
            "return_reason",
            "override_reason",
            "spec_changed",
            "comment",
            "items",
            "materials",
            "is_late",
            "version",
        ]
        read_only_fields = fields

    def get_items(self, obj):
        return [
            {
                "product_type": i.product_type.name,
                "length_mm": i.length_mm,
                "width_mm": i.width_mm,
                "thickness_mm": i.thickness_mm,
                "color": i.color,
                "quantity": i.quantity,
                "inserts": i.inserts,
                "area_m2": i.area_m2.quantize(Decimal("0.01")),
            }
            for i in obj.order.items.select_related("product_type")
        ]

    def get_materials(self, obj):
        if self.context.get("brief"):
            return None
        return services.material_status(obj)

    def get_is_late(self, obj):
        due = obj.order.due_date
        if obj.status in (ProductionJob.Status.DONE, ProductionJob.Status.CANCELLED) or not due:
            return False
        return (obj.planned_end and obj.planned_end > due) or date.today() > due


class JobViewSet(OrgScopedViewSet):
    queryset = ProductionJob.objects.select_related("order__customer", "responsible").prefetch_related("materials")
    serializer_class = JobSerializer
    filterset_fields = {"status": ["exact", "in"], "planned_start": ["gte", "lte"], "resource": ["exact"]}
    search_fields = ["order__number", "order__customer__name"]
    ordering = ["planned_start", "order__due_date"]
    http_method_names = ["get", "post"]

    def get_permissions(self):
        if self.request.method == "GET":
            return [require("production.view")()]
        return [require("production.edit")()]

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx["brief"] = self.action == "list" and self.request.query_params.get("materials") != "1"
        return ctx

    def _ok(self, job):
        job.refresh_from_db()
        return Response(JobSerializer(job, context={"request": self.request}).data)

    @action(detail=True, methods=["post"])
    def accept(self, request, pk=None):
        job = self.get_object()
        start, end = (
            parse_date(request.data.get("planned_start") or ""),
            parse_date(request.data.get("planned_end") or ""),
        )
        if not (start and end):
            raise BusinessRuleError(
                "Укажите даты начала и окончания.",
                field_errors={"planned_start": ["Обязательно."], "planned_end": ["Обязательно."]},
            )
        resource = Resource.objects.filter(
            organization=request.user.organization, pk=request.data.get("resource")
        ).first()
        services.accept(job, request.user, start, end, resource)
        return self._ok(job)

    @action(detail=True, methods=["post"], url_path="return")
    def return_to_sales(self, request, pk=None):
        job = self.get_object()
        services.return_to_sales(job, request.user, request.data.get("reason", ""))
        return self._ok(job)

    @action(detail=True, methods=["post"])
    @idempotent("job.start")
    def start(self, request, pk=None):
        job = self.get_object()
        services.start(job, request.user, request.data.get("override_reason", ""))
        return self._ok(job)

    @action(detail=True, methods=["post"])
    @idempotent("job.complete")
    def complete(self, request, pk=None):
        job = self.get_object()
        try:
            good = Decimal(str(request.data.get("good_output_m2")))
            scrap = Decimal(str(request.data.get("scrap_m2") or 0))
        except Exception as e:  # noqa: BLE001
            raise BusinessRuleError(
                "Укажите фактический выпуск, м².", field_errors={"good_output_m2": ["Обязательно."]}
            ) from e
        services.complete(
            job, request.user, good, scrap, request.data.get("scrap_reason", ""), request.data.get("consumption")
        )
        return self._ok(job)

    @action(detail=True, methods=["post"])
    def pause(self, request, pk=None):
        job = self.get_object()
        if job.status != ProductionJob.Status.IN_PROGRESS:
            raise BusinessRuleError("Приостановить можно задание в работе.")
        job.status = ProductionJob.Status.PAUSED
        job.comment = (job.comment + "\n" if job.comment else "") + f"Пауза: {request.data.get('reason', '')}"
        job.version += 1
        job.save()
        return self._ok(job)


class ResourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Resource
        fields = ["id", "name", "hours_per_shift", "shifts_per_day", "efficiency", "version"]


class ResourceViewSet(OrgScopedViewSet):
    """Участки/линии: читают все, меняет администратор (Настройки → Справочники)."""

    queryset = Resource.objects.order_by("created_at")
    serializer_class = ResourceSerializer
    pagination_class = None

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [require("admin.settings")()]

    def get_queryset(self):
        if self.action == "list":
            services.default_resource(self.request.user.organization)  # хотя бы «Цех (общая мощность)»
        return super().get_queryset()


class DowntimeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Downtime
        fields = ["id", "resource", "date", "hours", "reason"]


class DowntimeViewSet(OrgScopedViewSet):
    queryset = Downtime.objects.all()
    serializer_class = DowntimeSerializer
    filterset_fields = ["resource", "date"]

    def get_permissions(self):
        return [require("production.edit")()] if self.request.method != "GET" else [require("production.view")()]


@api_view(["GET"])
def load_view(request):
    """Загрузка цеха по дням: подтверждённые задания, потенциальные сделки отдельным слоем, мощность."""
    if not (request.user.has_code("production.view") or request.user.has_code("sales.view")):
        raise BusinessRuleError("Недостаточно прав.")
    start = parse_date(request.query_params.get("start") or "") or date.today()
    days = min(int(request.query_params.get("days", 14)), 92)
    resource = Resource.objects.filter(
        organization=request.user.organization, pk=request.query_params.get("resource")
    ).first()
    return Response(services.load(request.user.organization, start, days, resource))


@api_view(["GET"])
def production_summary(request):
    if not request.user.has_code("production.view"):
        raise BusinessRuleError("Недостаточно прав.")
    org = request.user.organization
    jobs = ProductionJob.objects.filter(organization=org, archived_at__isnull=True)
    month_start = date.today().replace(day=1)
    done = jobs.filter(status="done", actual_end__date__gte=month_start)
    out = sum((j.good_output_m2 or 0 for j in done), Decimal(0))
    scrap = sum((j.scrap_m2 or 0 for j in done), Decimal(0))
    active = jobs.filter(status__in=ProductionJob.ACTIVE)
    shortage = sum(1 for j in active.exclude(status="in_progress") if services.has_shortage(j))
    load = services.load(org, date.today(), 14)
    return Response(
        {
            "queue": jobs.filter(status="queue").count(),
            "in_progress": jobs.filter(status="in_progress").count(),
            "planned": jobs.filter(status__in=["accepted", "planned"]).count(),
            "done_month": done.count(),
            "output_m2_month": out,
            "scrap_m2_month": scrap,
            "load_14d_pct": load["total_load_pct"],
            "load_has_missing_norms": load["has_missing_norms"],
            "shortage_jobs": shortage,
            "late_jobs": sum(
                1
                for j in active.select_related("order")
                if j.order.due_date
                and ((j.planned_end and j.planned_end > j.order.due_date) or date.today() > j.order.due_date)
            ),
            "period_start": month_start,
            "until": date.today() + timedelta(days=13),
        }
    )
