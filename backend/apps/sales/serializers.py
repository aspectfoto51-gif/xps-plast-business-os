from rest_framework import serializers

from .models import Contact, Customer, Deal, Interaction, Order, OrderItem, OrderVersion
from .services import find_duplicates


class ContactSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(required=False)

    class Meta:
        model = Contact
        fields = ["id", "name", "position", "phone", "email"]


class CustomerSerializer(serializers.ModelSerializer):
    contacts = ContactSerializer(many=True, required=False)
    manager_name = serializers.CharField(source="manager.display_name", default=None, read_only=True)
    duplicates = serializers.SerializerMethodField()
    orders_count = serializers.IntegerField(source="orders.count", read_only=True)

    class Meta:
        model = Customer
        fields = [
            "id",
            "kind",
            "name",
            "inn",
            "phone",
            "email",
            "source",
            "manager",
            "manager_name",
            "notes",
            "contacts",
            "duplicates",
            "orders_count",
            "version",
            "created_at",
        ]

    def get_duplicates(self, obj):
        return [
            {"id": str(c.pk), "name": c.name, "phone": c.phone, "email": c.email}
            for c in find_duplicates(obj.organization, obj.phone, obj.email, exclude_id=obj.pk)
        ]

    def _contacts(self, customer, contacts):
        if contacts is None:
            return
        customer.contacts.all().delete()
        for c in contacts:
            c.pop("id", None)
            Contact.objects.create(customer=customer, **c)

    def create(self, validated):
        contacts = validated.pop("contacts", [])
        obj = super().create(validated)
        self._contacts(obj, contacts)
        return obj

    def update(self, instance, validated):
        contacts = validated.pop("contacts", None)
        obj = super().update(instance, validated)
        self._contacts(obj, contacts)
        return obj


class InteractionSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source="author.display_name", read_only=True)

    class Meta:
        model = Interaction
        fields = ["id", "text", "author_name", "created_at"]


class DealSerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source="customer.name", read_only=True)
    manager_name = serializers.CharField(source="manager.display_name", default=None, read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Deal
        fields = [
            "id",
            "customer",
            "customer_name",
            "title",
            "product_type",
            "area_m2",
            "amount",
            "probability",
            "expected_confirm_date",
            "expected_production_date",
            "next_step",
            "status",
            "status_label",
            "lost_reason",
            "manager",
            "manager_name",
            "closed_at",
            "version",
            "created_at",
        ]
        read_only_fields = ["closed_at"]

    def validate(self, attrs):
        status = attrs.get("status")
        if status == Deal.Status.LOST and not (attrs.get("lost_reason") or getattr(self.instance, "lost_reason", "")):
            raise serializers.ValidationError({"lost_reason": "Укажите причину отказа."})
        customer = attrs.get("customer")
        if customer and customer.organization_id != self.context["request"].user.organization_id:
            raise serializers.ValidationError({"customer": "Клиент не найден."})
        return attrs


class OrderItemSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(required=False)
    product_type_name = serializers.CharField(source="product_type.name", read_only=True)
    area_m2 = serializers.DecimalField(max_digits=18, decimal_places=4, read_only=True)
    amount = serializers.DecimalField(max_digits=18, decimal_places=2, read_only=True)
    problems = serializers.SerializerMethodField()
    exception_approved = serializers.SerializerMethodField()

    class Meta:
        model = OrderItem
        fields = [
            "id",
            "product_type",
            "product_type_name",
            "length_mm",
            "width_mm",
            "thickness_mm",
            "color",
            "quantity",
            "price_per_m2",
            "inserts",
            "inserts_count",
            "inserts_price",
            "cuts_count",
            "cutting_price",
            "note",
            "area_m2",
            "amount",
            "problems",
            "exception_approved",
        ]

    def validate_cutting_price(self, v):
        if v < 0:
            raise serializers.ValidationError("Цена раскроя не может быть отрицательной.")
        return v

    def validate_inserts_price(self, v):
        if v < 0:
            raise serializers.ValidationError("Цена закладных не может быть отрицательной.")
        return v

    def get_problems(self, obj):
        return obj.dimension_problems()

    def get_exception_approved(self, obj):
        return bool(obj.exception_approved_by_id)


class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, required=False)
    customer_name = serializers.CharField(source="customer.name", read_only=True)
    manager_name = serializers.CharField(source="manager.display_name", default=None, read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    payment_label = serializers.CharField(source="get_payment_status_display", read_only=True)
    totals = serializers.SerializerMethodField()
    job = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = [
            "id",
            "number",
            "customer",
            "customer_name",
            "deal",
            "manager",
            "manager_name",
            "status",
            "status_label",
            "payment_status",
            "payment_label",
            "paid_amount",
            "vat_mode",
            "vat_rate",
            "discount_amount",
            "services_amount",
            "due_date",
            "payment_terms",
            "shipment_plan",
            "comment",
            "spec_version",
            "submitted_at",
            "shipped_at",
            "cancel_reason",
            "items",
            "totals",
            "job",
            "version",
            "created_at",
        ]
        read_only_fields = ["number", "status", "spec_version", "submitted_at", "shipped_at", "cancel_reason"]

    def get_totals(self, obj):
        return obj.totals()

    def get_job(self, obj):
        job = obj.jobs.order_by("batch_no").first()
        if not job:
            return None
        return {
            "id": str(job.pk),
            "status": job.status,
            "status_label": job.get_status_display(),
            "planned_start": job.planned_start,
            "planned_end": job.planned_end,
            "return_reason": job.return_reason,
            "spec_changed": job.spec_changed,
        }

    def validate(self, attrs):
        if self.instance and self.instance.status not in Order.EDITABLE and "items" in attrs:
            raise serializers.ValidationError(
                "Позиции нельзя менять после передачи. Используйте «Изменить спецификацию»."
            )
        org_id = self.context["request"].user.organization_id
        for it in attrs.get("items", []):
            if it["product_type"].organization_id != org_id:
                raise serializers.ValidationError({"items": "Тип панели не найден."})
        return attrs

    def _items(self, order, items):
        if items is None:
            return
        keep = {}
        for old in order.items.all():
            keep[old.pk] = old.exception_approved_by_id
        order.items.all().delete()
        for it in items:
            old_id = it.pop("id", None)
            item = OrderItem(order=order, **it)
            if old_id in keep and keep[old_id] and not item.dimension_problems() == []:
                item.exception_approved_by_id = keep[old_id]
            item.save()

    def create(self, validated):
        from .services import next_order_number

        items = validated.pop("items", [])
        validated["number"] = next_order_number(validated["organization"])
        order = Order.objects.create(**validated)
        self._items(order, items)
        return order

    def update(self, instance, validated):
        items = validated.pop("items", None)
        order = super().update(instance, validated)
        self._items(order, items)
        return order


class OrderVersionSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source="author.display_name", default=None, read_only=True)

    class Meta:
        model = OrderVersion
        fields = ["number", "snapshot", "reason", "author_name", "created_at"]
