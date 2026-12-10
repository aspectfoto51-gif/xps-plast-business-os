from datetime import date, timedelta

from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework.decorators import action, api_view
from rest_framework.response import Response

from apps.core.exceptions import BusinessRuleError
from apps.core.idempotency import idempotent
from apps.core.permissions import require
from apps.core.viewsets import OrgScopedViewSet

from . import services
from .models import Customer, Deal, Order
from .serializers import (
    CustomerSerializer,
    DealSerializer,
    InteractionSerializer,
    OrderSerializer,
    OrderVersionSerializer,
)


class SalesPermMixin:
    view_perm, edit_perm = "sales.view", "sales.edit"

    def get_permissions(self):
        if self.action in ("list", "retrieve", "versions", "interactions") and self.request.method == "GET":
            return [require(self.view_perm)()]
        return [require(self.edit_perm)()]


class CustomerViewSet(SalesPermMixin, OrgScopedViewSet):
    queryset = Customer.objects.select_related("manager").prefetch_related("contacts").order_by("name")
    serializer_class = CustomerSerializer
    search_fields = ["name", "phone", "email", "inn"]
    filterset_fields = ["manager", "source", "kind"]

    def perform_create(self, serializer):
        serializer.validated_data.setdefault("manager", self.request.user)
        super().perform_create(serializer)

    @action(detail=False, methods=["get"], url_path="check-duplicates")
    def check_duplicates(self, request):
        dups = services.find_duplicates(
            request.user.organization,
            request.query_params.get("phone", ""),
            request.query_params.get("email", ""),
            request.query_params.get("exclude"),
        )
        return Response([{"id": str(c.pk), "name": c.name, "phone": c.phone, "email": c.email} for c in dups])

    @action(detail=True, methods=["get", "post"])
    def interactions(self, request, pk=None):
        customer = self.get_object()
        if request.method == "POST":
            s = InteractionSerializer(data=request.data)
            s.is_valid(raise_exception=True)
            s.save(customer=customer, author=request.user)
            return Response(s.data, status=201)
        return Response(InteractionSerializer(customer.interactions.select_related("author"), many=True).data)


class DealViewSet(SalesPermMixin, OrgScopedViewSet):
    queryset = Deal.objects.select_related("customer", "manager").order_by("-created_at")
    serializer_class = DealSerializer
    search_fields = ["title", "customer__name"]
    filterset_fields = ["status", "manager", "customer"]

    def perform_create(self, serializer):
        serializer.validated_data.setdefault("manager", self.request.user)
        super().perform_create(serializer)

    def after_update(self, obj, before):
        if obj.status in (Deal.Status.WON, Deal.Status.LOST) and not obj.closed_at:
            obj.closed_at = timezone.now()
            obj.save(update_fields=["closed_at"])

    @action(detail=True, methods=["post"], url_path="create-order")
    def create_order(self, request, pk=None):
        """Продажник создаёт заказ из выигранной сделки."""
        deal = self.get_object()
        if deal.status != Deal.Status.WON:
            raise BusinessRuleError("Заказ создаётся из выигранной сделки.")
        existing = deal.orders.exclude(status=Order.Status.CANCELLED).first()
        if existing:
            return Response(OrderSerializer(existing, context={"request": request}).data)
        s = OrderSerializer(
            data={"customer": deal.customer_id, "deal": deal.pk, "manager": request.user.pk},
            context={"request": request},
        )
        s.is_valid(raise_exception=True)
        order = s.save(organization=request.user.organization, created_by=request.user, updated_by=request.user)
        return Response(OrderSerializer(order, context={"request": request}).data, status=201)


class OrderViewSet(SalesPermMixin, OrgScopedViewSet):
    queryset = Order.objects.select_related("customer", "manager").prefetch_related("items__product_type", "jobs")
    serializer_class = OrderSerializer
    search_fields = ["number", "customer__name"]
    filterset_fields = {
        "status": ["exact", "in"],
        "customer": ["exact"],
        "manager": ["exact"],
        "payment_status": ["exact"],
        "due_date": ["gte", "lte"],
    }
    ordering_fields = ["due_date", "created_at", "number"]
    ordering = ["-created_at"]

    def get_permissions(self):
        if self.request.method == "GET" and getattr(self.request.user, "has_code", lambda c: False)("production.view"):
            return [require("production.view")()]
        return super().get_permissions()

    def perform_create(self, serializer):
        serializer.validated_data.setdefault("manager", self.request.user)
        super().perform_create(serializer)

    def _ok(self, order):
        order.refresh_from_db()
        return Response(OrderSerializer(order, context={"request": self.request}).data)

    @action(detail=True, methods=["post"])
    def agree(self, request, pk=None):
        order = self.get_object()
        if order.status != Order.Status.DRAFT:
            raise BusinessRuleError("Согласовать можно черновик.", code="invalid_status")
        order.status = Order.Status.AGREED
        order.version += 1
        order.save(update_fields=["status", "version", "updated_at"])
        return self._ok(order)

    @action(detail=True, methods=["post"], url_path="submit-to-production")
    @idempotent("order.submit")
    def submit_to_production(self, request, pk=None):
        order = self.get_object()
        services.submit_to_production(order, request.user, request)
        return self._ok(order)

    @action(detail=True, methods=["post"], url_path="check-submit")
    def check_submit(self, request, pk=None):
        return Response({"problems": services.validate_for_submit(self.get_object())})

    @action(detail=True, methods=["post"])
    def revise(self, request, pk=None):
        order = self.get_object()
        services.revise(order, request.user, request.data.get("reason", ""))
        return self._ok(order)

    @action(detail=True, methods=["post"])
    def ship(self, request, pk=None):
        if not (request.user.has_code("sales.edit") or request.user.has_code("inventory.edit")):
            raise BusinessRuleError("Недостаточно прав.")
        order = self.get_object()
        services.ship(order, request.user)
        return self._ok(order)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        order = self.get_object()
        services.cancel(order, request.user, request.data.get("reason", ""))
        return self._ok(order)

    @action(detail=True, methods=["post"], url_path="approve-exception")
    def approve_exception(self, request, pk=None):
        """Руководитель подтверждает нестандартные габариты позиции."""
        if not request.user.has_code("sales.approve_exceptions"):
            raise BusinessRuleError("Подтвердить может только руководитель.")
        order = self.get_object()
        order.items.filter(pk=request.data.get("item_id")).update(exception_approved_by=request.user)
        return self._ok(order)

    @action(detail=True, methods=["get"])
    def versions(self, request, pk=None):
        return Response(OrderVersionSerializer(self.get_object().versions.select_related("author"), many=True).data)


@api_view(["GET"])
def sales_dashboard(request):
    """Панель продаж: воронка, источники, конверсия, средний чек, выручка, подтверждённый и потенциальный объём."""
    if not request.user.has_code("sales.view"):
        raise BusinessRuleError("Недостаточно прав.")
    org = request.user.organization
    since = date.today() - timedelta(days=int(request.query_params.get("days", 90)))
    deals = Deal.objects.filter(organization=org, archived_at__isnull=True)
    funnel = {s: deals.filter(status=s).count() for s, _ in Deal.Status.choices}
    period = deals.filter(created_at__date__gte=since)
    closed = period.filter(status__in=[Deal.Status.WON, Deal.Status.LOST]).count()
    won = period.filter(status=Deal.Status.WON).count()
    by_source = list(
        period.values("customer__source")
        .annotate(n=Count("id"), won=Count("id", filter=Q(status="won")))
        .order_by("-n")
    )
    orders = Order.objects.filter(organization=org, archived_at__isnull=True).exclude(status=Order.Status.CANCELLED)
    shipped = [o for o in orders.filter(shipped_at__date__gte=since).prefetch_related("items")]
    revenue = sum((o.totals()["net_revenue"] for o in shipped), 0)
    confirmed = [o for o in orders.filter(status__in=Order.ACTIVE).prefetch_related("items")]
    potential = deals.filter(status__in=Deal.OPEN).aggregate(area=Sum("area_m2"), amount=Sum("amount"))
    show_money = request.user.has_code("finance.balances") or request.user.has_code("sales.edit")
    return Response(
        {
            "period_days": (date.today() - since).days,
            "funnel": funnel,
            "conversion_pct": round(won / closed * 100, 1) if closed else None,
            "by_source": [
                {"source": r["customer__source"] or "не указан", "deals": r["n"], "won": r["won"]} for r in by_source
            ],
            "revenue": revenue if show_money else None,
            "avg_check": round(revenue / len(shipped), 2) if shipped and show_money else None,
            "confirmed_area_m2": sum((o.totals()["area_m2"] for o in confirmed), 0),
            "confirmed_orders": len(confirmed),
            "potential_area_m2": potential["area"],
            "potential_amount": potential["amount"],
        }
    )
