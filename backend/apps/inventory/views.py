from decimal import Decimal

from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action, api_view
from rest_framework.response import Response

from apps.audit.services import record
from apps.catalog.models import Material
from apps.core.exceptions import BusinessRuleError
from apps.core.permissions import require

from . import services
from .models import StockMovement


class MovementSerializer(serializers.ModelSerializer):
    material_name = serializers.CharField(source="material.name", read_only=True)
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    author = serializers.CharField(source="created_by.display_name", default=None, read_only=True)
    quantity = serializers.DecimalField(max_digits=18, decimal_places=4, write_only=True)

    class Meta:
        model = StockMovement
        fields = [
            "id",
            "material",
            "material_name",
            "warehouse",
            "kind",
            "kind_label",
            "delta",
            "quantity",
            "status",
            "posted_at",
            "comment",
            "reversal_of",
            "production_job",
            "purchase_item",
            "author",
            "created_at",
        ]
        read_only_fields = [
            "delta",
            "status",
            "posted_at",
            "reversal_of",
            "production_job",
            "purchase_item",
            "warehouse",
        ]

    def validate(self, attrs):
        user = self.context["request"].user
        if attrs["material"].organization_id != user.organization_id:
            raise serializers.ValidationError({"material": "Материал не найден."})
        kind, qty = attrs["kind"], attrs["quantity"]
        if kind in ("reversal", "transfer_in", "transfer_out"):
            raise serializers.ValidationError({"kind": "Этот тип создаётся автоматически."})
        if kind != "adjustment" and qty <= 0:
            raise serializers.ValidationError({"quantity": "Количество должно быть больше нуля."})
        if kind == "adjustment" and qty == 0:
            raise serializers.ValidationError({"quantity": "Укажите отклонение (+/−)."})
        if kind in ("scrap", "adjustment") and not attrs.get("comment", "").strip():
            raise serializers.ValidationError({"comment": "Укажите причину."})
        return attrs


class MovementViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet
):
    """Журнал движений. Создание сразу проводит движение; исправление — только сторно."""

    serializer_class = MovementSerializer
    filterset_fields = ["material", "kind", "status", "production_job"]
    ordering = ["-created_at"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [require("inventory.view")()]
        return [require("inventory.edit")()]

    def get_queryset(self):
        return StockMovement.objects.filter(organization=self.request.user.organization).select_related(
            "material", "created_by"
        )

    def create(self, request, *args, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        with transaction.atomic():
            m = services.create_and_post(
                request.user.organization,
                material=d["material"],
                kind=d["kind"],
                quantity=d["quantity"],
                user=request.user,
                comment=d.get("comment", ""),
            )
            record(request, m, "post")
        return Response(MovementSerializer(m, context={"request": request}).data, status=201)

    @action(detail=True, methods=["post"])
    def reverse(self, request, pk=None):
        m = self.get_object()
        with transaction.atomic():
            rev = services.reverse(m, request.user, request.data.get("comment", ""))
            record(request, m, "reverse", reason=request.data.get("comment", ""))
        return Response(MovementSerializer(rev, context={"request": request}).data, status=201)


@extend_schema(responses={200: dict})
@api_view(["GET"])
def balances(request):
    """Остатки: остаток, резерв, доступно, ожидается, минимальный уровень, прогноз даты дефицита."""
    if not request.user.has_code("inventory.view") and not request.user.has_code("procurement.view"):
        raise BusinessRuleError("Недостаточно прав.", code="forbidden")
    from apps.procurement.services import projection

    rows = projection(request.user.organization, int(request.query_params.get("horizon", 60)))
    if not request.user.has_code("procurement.prices"):
        pass
    return Response(rows)


def material_balance(material: Material) -> dict:
    b = services.balance(material.pk)
    return {k: (v if isinstance(v, Decimal) else v) for k, v in b.items()}
