from decimal import Decimal, InvalidOperation

from rest_framework import serializers

from apps.core.permissions import require
from apps.core.viewsets import OrgScopedViewSet

from .models import BomItem, BomVersion, Material, ProductType


class ProductTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductType
        fields = [
            "id",
            "name",
            "technology",
            "min_length_mm",
            "max_length_mm",
            "min_width_mm",
            "max_width_mm",
            "thicknesses_mm",
            "base_price",
            "thickness_prices",
            "version",
        ]

    def validate_thickness_prices(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Ожидается таблица «толщина → цена»")
        out = {}
        for k, v in value.items():
            if v in (None, ""):
                continue
            try:
                t, price = int(k), Decimal(str(v).replace(",", ".").replace(" ", ""))
            except (ValueError, InvalidOperation):
                raise serializers.ValidationError(f"Неверная цена для толщины {k}") from None
            if t <= 0 or price < 0:
                raise serializers.ValidationError(f"Неверная цена для толщины {k}")
            out[str(t)] = str(price.quantize(Decimal("0.01")))
        return out

    def validate_thicknesses_mm(self, value):
        if not isinstance(value, list) or not all(isinstance(x, int) and x > 0 for x in value):
            raise serializers.ValidationError("Укажите толщины целыми числами в мм, например [50, 80, 100]")
        return sorted(set(value))


class MaterialSerializer(serializers.ModelSerializer):
    unit_label = serializers.CharField(source="get_unit_display", read_only=True)
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)

    class Meta:
        model = Material
        fields = [
            "id",
            "sku",
            "name",
            "kind",
            "kind_label",
            "unit",
            "unit_label",
            "price",
            "supplier",
            "min_stock",
            "target_stock",
            "lead_time_days",
            "safety_days",
            "pack_size",
            "version",
        ]

    def to_representation(self, obj):
        data = super().to_representation(obj)
        user = self.context["request"].user
        if not (user.has_code("procurement.prices") or user.has_code("finance.view")):
            data["price"] = None  # закупочные цены — по отдельному разрешению
        return data


class BomItemSerializer(serializers.ModelSerializer):
    material_name = serializers.CharField(source="material.name", read_only=True)

    class Meta:
        model = BomItem
        fields = ["id", "material", "material_name", "basis", "quantity", "surfaces", "waste_pct"]


class BomVersionSerializer(serializers.ModelSerializer):
    items = BomItemSerializer(many=True, read_only=True)

    class Meta:
        model = BomVersion
        fields = [
            "id",
            "product_type",
            "number",
            "thickness_mm",
            "valid_from",
            "approved",
            "comment",
            "items",
            "version",
        ]


class ProductTypeViewSet(OrgScopedViewSet):
    queryset = ProductType.objects.order_by("name")
    serializer_class = ProductTypeSerializer
    pagination_class = None

    def get_permissions(self):
        return [require("admin.settings")()] if self.action not in ("list", "retrieve") else super().get_permissions()


class MaterialViewSet(OrgScopedViewSet):
    queryset = Material.objects.order_by("name")
    serializer_class = MaterialSerializer
    search_fields = ["sku", "name"]
    filterset_fields = ["kind"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [require("procurement.edit")()]


class BomViewSet(OrgScopedViewSet):
    queryset = BomVersion.objects.prefetch_related("items__material").order_by("product_type__name", "-number")
    serializer_class = BomVersionSerializer
    filterset_fields = ["product_type", "approved"]
    http_method_names = ["get"]
