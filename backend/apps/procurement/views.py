from django.db import transaction
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.exceptions import BusinessRuleError
from apps.core.idempotency import idempotent
from apps.core.permissions import require
from apps.core.viewsets import OrgScopedViewSet

from . import services
from .models import PurchaseItem, PurchaseOrder, Supplier


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = [
            "id",
            "name",
            "inn",
            "contact_person",
            "phone",
            "email",
            "terms",
            "lead_time_days",
            "notes",
            "version",
        ]


class PurchaseItemSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(required=False)
    material_name = serializers.CharField(source="material.name", read_only=True)
    unit = serializers.CharField(source="material.get_unit_display", read_only=True)
    remaining = serializers.DecimalField(max_digits=18, decimal_places=4, read_only=True)

    class Meta:
        model = PurchaseItem
        fields = ["id", "material", "material_name", "unit", "quantity", "price", "received_quantity", "remaining"]
        read_only_fields = ["received_quantity"]


class PurchaseOrderSerializer(serializers.ModelSerializer):
    items = PurchaseItemSerializer(many=True)
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    total = serializers.SerializerMethodField()
    is_overdue = serializers.SerializerMethodField()

    class Meta:
        model = PurchaseOrder
        fields = [
            "id",
            "number",
            "supplier",
            "supplier_name",
            "status",
            "status_label",
            "order_date",
            "expected_date",
            "payment_date",
            "currency",
            "rate",
            "comment",
            "cancel_reason",
            "items",
            "total",
            "is_overdue",
            "version",
            "created_at",
        ]
        read_only_fields = ["number", "status"]

    def get_total(self, obj):
        return sum((i.quantity * i.price for i in obj.items.all()), 0)

    def get_is_overdue(self, obj):
        from datetime import date

        return bool(obj.expected_date and obj.expected_date < date.today() and obj.status in PurchaseOrder.OPEN)

    def validate(self, attrs):
        if self.instance and self.instance.status not in (PurchaseOrder.Status.DRAFT,):
            raise serializers.ValidationError("Изменять можно только черновик.")
        return attrs

    def _save_items(self, po, items):
        po.items.all().delete()
        for it in items:
            it.pop("id", None)
            PurchaseItem.objects.create(order=po, **it)

    def create(self, validated):
        items = validated.pop("items")
        po = PurchaseOrder.objects.create(number=services.next_po_number(validated["organization"]), **validated)
        self._save_items(po, items)
        return po

    def update(self, instance, validated):
        items = validated.pop("items", None)
        po = super().update(instance, validated)
        if items is not None:
            self._save_items(po, items)
        return po


class SupplierViewSet(OrgScopedViewSet):
    queryset = Supplier.objects.order_by("name")
    serializer_class = SupplierSerializer
    search_fields = ["name", "inn"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [require("procurement.view")()]
        return [require("procurement.edit")()]


class PurchaseOrderViewSet(OrgScopedViewSet):
    queryset = PurchaseOrder.objects.select_related("supplier").prefetch_related("items__material")
    serializer_class = PurchaseOrderSerializer
    filterset_fields = ["status", "supplier"]
    ordering = ["-number"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [require("procurement.view")()]
        return [require("procurement.edit")()]

    def _transition(self, request, allowed_from, to):
        po = self.get_object()
        if po.status not in allowed_from:
            raise BusinessRuleError("Действие недоступно в текущем статусе.", code="invalid_status")
        po.status = to
        if to == PurchaseOrder.Status.CANCELLED:
            reason = request.data.get("reason", "").strip()
            if not reason:
                raise BusinessRuleError("Укажите причину отмены.", field_errors={"reason": ["Обязательно."]})
            po.cancel_reason = reason
        if to == PurchaseOrder.Status.ORDERED and not po.order_date:
            from datetime import date

            po.order_date = date.today()
        po.version += 1
        po.save()
        return Response(self.get_serializer(po).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self._transition(request, [PurchaseOrder.Status.DRAFT], PurchaseOrder.Status.APPROVED)

    @action(detail=True, methods=["post"], url_path="mark-ordered")
    def mark_ordered(self, request, pk=None):
        return self._transition(request, [PurchaseOrder.Status.APPROVED], PurchaseOrder.Status.ORDERED)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        """Отмена не удаляет уже принятые материалы."""
        return self._transition(
            request, [PurchaseOrder.Status.DRAFT, *PurchaseOrder.OPEN], PurchaseOrder.Status.CANCELLED
        )

    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        return self._transition(
            request, [PurchaseOrder.Status.RECEIVED, PurchaseOrder.Status.PARTIAL], PurchaseOrder.Status.CLOSED
        )

    @action(detail=True, methods=["post"])
    @idempotent("purchase_order.receive")
    def receive(self, request, pk=None):
        po = self.get_object()
        with transaction.atomic():
            po = services.receive(po, request.user, request.data.get("lines", {}))
        return Response(self.get_serializer(po).data)
