from datetime import date, timedelta
from decimal import Decimal

from django.utils.dateparse import parse_date
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action, api_view, parser_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.exceptions import BusinessRuleError
from apps.core.idempotency import idempotent
from apps.core.permissions import require
from apps.core.viewsets import OrgScopedViewSet

from . import services
from .models import Account, Budget, Category, PlannedPayment, Transaction


def _check(request, code):
    if not request.user.has_code(code):
        raise BusinessRuleError("Недостаточно прав.", code="forbidden")


def _period(request):
    today = date.today()
    start = parse_date(request.query_params.get("start") or "") or today.replace(day=1)
    end = parse_date(request.query_params.get("end") or "") or today
    if start > end:
        raise BusinessRuleError("Начало периода позже окончания.")
    return start, end


class FinancePerm:
    def get_permissions(self):
        if self.request.method == "GET":
            return [require("finance.view")()]
        return [require("finance.edit")()]


class AccountSerializer(serializers.ModelSerializer):
    balance = serializers.SerializerMethodField()

    class Meta:
        model = Account
        fields = ["id", "name", "kind", "currency", "opening_balance", "opening_date", "balance", "version"]

    def get_balance(self, obj):
        if not self.context["request"].user.has_code("finance.balances"):
            return None
        return services.account_balance(obj)


class AccountViewSet(FinancePerm, OrgScopedViewSet):
    queryset = Account.objects.all()
    serializer_class = AccountSerializer
    pagination_class = None


class CategorySerializer(serializers.ModelSerializer):
    group_label = serializers.CharField(source="get_group_display", read_only=True)

    class Meta:
        model = Category
        fields = ["id", "name", "direction", "group", "group_label", "version"]


class CategoryViewSet(FinancePerm, OrgScopedViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    pagination_class = None

    def get_queryset(self):
        services.ensure_categories(self.request.user.organization)
        return super().get_queryset()


class PlannedSerializer(serializers.ModelSerializer):
    remaining = serializers.DecimalField(max_digits=18, decimal_places=2, read_only=True)
    category_name = serializers.CharField(source="category.name", default=None, read_only=True)
    order_number = serializers.CharField(source="order.number", default=None, read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    is_overdue = serializers.SerializerMethodField()
    reschedule_reason = serializers.CharField(write_only=True, required=False, allow_blank=True)

    class Meta:
        model = PlannedPayment
        fields = [
            "id",
            "direction",
            "amount",
            "paid_amount",
            "remaining",
            "date",
            "original_date",
            "account",
            "category",
            "category_name",
            "counterparty",
            "order",
            "order_number",
            "purchase_order",
            "mandatory",
            "confidence",
            "status",
            "status_label",
            "comment",
            "is_overdue",
            "reschedule_reason",
            "version",
        ]
        read_only_fields = ["paid_amount", "status", "original_date"]

    def get_is_overdue(self, obj):
        return obj.remaining > 0 and obj.date < date.today()

    def validate(self, attrs):
        cat = attrs.get("category")
        direction = attrs.get("direction") or getattr(self.instance, "direction", None)
        if cat and cat.direction != direction:
            raise serializers.ValidationError({"category": "Статья не подходит к направлению."})
        if self.instance and "date" in attrs and attrs["date"] != self.instance.date:
            if not attrs.get("reschedule_reason", "").strip():
                raise serializers.ValidationError({"reschedule_reason": "Укажите причину переноса даты."})
        return attrs

    def update(self, instance, validated):
        reason = validated.pop("reschedule_reason", "")
        if "date" in validated and validated["date"] != instance.date:
            instance.original_date = instance.original_date or instance.date
            instance.comment = (instance.comment + "\n" if instance.comment else "") + (
                f"Перенос с {instance.date:%d.%m.%Y} на {validated['date']:%d.%m.%Y}: {reason}"
            )
        return super().update(instance, validated)

    def create(self, validated):
        validated.pop("reschedule_reason", None)
        return super().create(validated)


class PlannedViewSet(FinancePerm, OrgScopedViewSet):
    queryset = PlannedPayment.objects.select_related("category", "order")
    serializer_class = PlannedSerializer
    filterset_fields = {"status": ["exact", "in"], "direction": ["exact"], "date": ["gte", "lte"], "order": ["exact"]}
    ordering = ["date"]

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        p = self.get_object()
        reason = request.data.get("reason", "").strip()
        if not reason:
            raise BusinessRuleError("Укажите причину.", field_errors={"reason": ["Обязательно."]})
        p.status = PlannedPayment.Status.CANCELLED
        p.comment = (p.comment + "\n" if p.comment else "") + f"Отменён: {reason}"
        p.version += 1
        p.save()
        record(request, p, "cancel", reason=reason)
        return Response(self.get_serializer(p).data)


class TransactionSerializer(serializers.ModelSerializer):
    account_name = serializers.CharField(source="account.name", read_only=True)
    category_name = serializers.CharField(source="category.name", default=None, read_only=True)
    order_number = serializers.CharField(source="order.number", default=None, read_only=True)
    is_transfer = serializers.BooleanField(read_only=True)
    is_reversed = serializers.SerializerMethodField()
    author = serializers.CharField(source="created_by.display_name", default=None, read_only=True)

    class Meta:
        model = Transaction
        fields = [
            "id",
            "account",
            "account_name",
            "date",
            "direction",
            "amount",
            "category",
            "category_name",
            "counterparty",
            "order",
            "order_number",
            "purchase_order",
            "planned_payment",
            "comment",
            "is_transfer",
            "reversal_of",
            "is_reversed",
            "author",
            "created_at",
        ]
        read_only_fields = ["reversal_of"]

    def get_is_reversed(self, obj):
        return hasattr(obj, "reversed_by") and obj.reversed_by is not None

    def validate(self, attrs):
        org = self.context["request"].user.organization_id
        for f in ("account", "category", "order", "purchase_order", "planned_payment"):
            v = attrs.get(f)
            if v is not None and v.organization_id != org:
                raise serializers.ValidationError({f: "Не найдено."})
        if attrs["amount"] <= 0:
            raise serializers.ValidationError({"amount": "Сумма должна быть больше нуля."})
        return attrs


class TransactionViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet
):
    """Операции проводятся сразу и не редактируются; исправление — сторно."""

    serializer_class = TransactionSerializer
    filterset_fields = {
        "account": ["exact"],
        "direction": ["exact"],
        "category": ["exact"],
        "date": ["gte", "lte"],
        "order": ["exact"],
    }
    search_fields = ["counterparty", "comment"]
    ordering = ["-date", "-created_at"]

    def get_permissions(self):
        return [require("finance.view")()] if self.request.method == "GET" else [require("finance.edit")()]

    def get_queryset(self):
        return Transaction.objects.filter(organization=self.request.user.organization).select_related(
            "account", "category", "order", "created_by", "reversed_by"
        )

    @idempotent("finance.post")
    def create(self, request, *args, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        t = services.post(request.user.organization, request.user, **s.validated_data)
        record(request, t, "post")
        return Response(self.get_serializer(t).data, status=201)

    @action(detail=True, methods=["post"])
    def reverse(self, request, pk=None):
        t = self.get_object()
        rev = services.reverse(t, request.user, request.data.get("reason", ""))
        record(request, t, "reverse", reason=request.data.get("reason", ""))
        return Response(self.get_serializer(rev).data, status=201)

    @action(detail=False, methods=["post"])
    @idempotent("finance.transfer")
    def transfer(self, request):
        org = request.user.organization
        src = Account.objects.filter(organization=org, pk=request.data.get("from_account")).first()
        dst = Account.objects.filter(organization=org, pk=request.data.get("to_account")).first()
        if not src or not dst:
            raise BusinessRuleError("Выберите оба счёта.")
        on = parse_date(request.data.get("date") or "") or date.today()
        out, _ = services.transfer(
            org,
            request.user,
            src,
            dst,
            Decimal(str(request.data.get("amount") or 0)),
            on,
            request.data.get("comment", ""),
        )
        return Response(self.get_serializer(out).data, status=201)

    @action(detail=False, methods=["post"], url_path="import-preview")
    @parser_classes([MultiPartParser, FormParser])
    def import_preview(self, request):
        account = Account.objects.filter(organization=request.user.organization, pk=request.data.get("account")).first()
        f = request.FILES.get("file")
        if not account or not f:
            raise BusinessRuleError("Выберите счёт и файл.")
        if f.size > 5 * 1024 * 1024:
            raise BusinessRuleError("Файл больше 5 МБ.")
        return Response(services.import_preview(request.user.organization, account, f.name, f.read()))

    @action(detail=False, methods=["post"], url_path="import-confirm")
    def import_confirm(self, request):
        account = Account.objects.filter(organization=request.user.organization, pk=request.data.get("account")).first()
        if not account:
            raise BusinessRuleError("Выберите счёт.")
        n = services.import_confirm(request.user.organization, request.user, account, request.data.get("rows", []))
        return Response({"created": n})


TransactionViewSet.parser_classes = [JSONParser, MultiPartParser, FormParser]


class BudgetSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)

    class Meta:
        model = Budget
        fields = ["id", "month", "category", "category_name", "amount", "version"]

    def validate_month(self, v):
        return v.replace(day=1)


class BudgetViewSet(FinancePerm, OrgScopedViewSet):
    queryset = Budget.objects.select_related("category")
    serializer_class = BudgetSerializer
    filterset_fields = {"month": ["exact", "gte", "lte"]}
    pagination_class = None


@api_view(["GET"])
def cashflow_report(request):
    _check(request, "finance.view")
    start, end = _period(request)
    data = services.cashflow(request.user.organization, start, end)
    if not request.user.has_code("finance.balances"):
        data["opening"] = data["closing"] = None
    return Response(data)


@api_view(["GET"])
def pnl_report(request):
    _check(request, "finance.view")
    start, end = _period(request)
    data = services.pnl(request.user.organization, start, end)
    if not request.user.has_code("finance.balances"):
        data["net_profit"] = data["net_margin_pct"] = None
    data["orders"] = services.order_profitability(request.user.organization, start, end)
    return Response(data)


@api_view(["GET"])
def plan_fact_report(request):
    _check(request, "finance.view")
    start, end = _period(request)
    return Response(services.plan_fact(request.user.organization, start, end))


@api_view(["GET"])
def forecast_report(request):
    _check(request, "finance.balances")
    p = request.query_params
    horizon = int(p.get("horizon", 30))
    if horizon not in (7, 30, 60, 90):
        raise BusinessRuleError("Горизонт: 7, 30, 60 или 90 дней.")
    return Response(
        services.forecast(
            request.user.organization,
            horizon,
            p.get("scenario", "base"),
            int(p.get("income_delay_days") or 0),
            Decimal(p.get("expense_growth_pct") or 0),
        )
    )


@api_view(["POST"])
def what_if_view(request):
    _check(request, "finance.view")
    base = services.baseline(request.user.organization, int(request.data.get("days") or 90))
    for k in ("price_per_m2", "area_m2", "material_per_m2", "fixed_per_month"):  # ручная правка базы
        if request.data.get(f"base_{k}") not in (None, ""):
            base[k] = Decimal(str(request.data[f"base_{k}"]))
    keys = ("price_pct", "volume_pct", "material_pct", "fixed_pct", "capacity_pct", "payment_delay_days")
    res = services.what_if(base, **{k: request.data.get(k) or 0 for k in keys})
    res["base"] = base
    return Response(res)


@api_view(["POST"])
def goal_plan_view(request):
    _check(request, "finance.view")
    d = request.data
    try:
        price, var, fixed = (Decimal(str(d[k])) for k in ("price", "variable", "fixed"))
    except Exception as e:  # noqa: BLE001
        raise BusinessRuleError("Укажите цену, переменные и постоянные затраты.") from e
    tr = Decimal(str(d["target_revenue"])) if d.get("target_revenue") not in (None, "") else None
    tp = Decimal(str(d["target_profit"])) if d.get("target_profit") not in (None, "") else None
    return Response(services.goal_plan(price, var, fixed, tr, tp))


@api_view(["GET"])
def finance_summary(request):
    """Плашки для главной собственника и раздела финансов."""
    _check(request, "finance.view")
    org = request.user.organization
    today = date.today()
    month = today.replace(day=1)
    pl = services.pnl(org, month, today)
    show = request.user.has_code("finance.balances")
    fc = services.forecast(org, 30) if show else None
    overdue = PlannedPayment.objects.filter(organization=org, status__in=["open", "partial"], date__lt=today)
    return Response(
        {
            "month_start": month,
            "revenue_month": pl["revenue"],
            "gross_profit_month": pl["gross_profit"],
            "net_profit_month": pl["net_profit"] if show else None,
            "unknown": pl["unknown"],
            "cash": services.total_balance(org) if show else None,
            "forecast_min_balance": fc["min_balance"] if fc else None,
            "forecast_min_date": fc["min_date"] if fc else None,
            "first_gap_date": fc["first_gap_date"] if fc else None,
            "buffer_breach_date": fc["buffer_breach_date"] if fc else None,
            "overdue_in": sum((p.remaining for p in overdue.filter(direction="in")), Decimal(0)),
            "overdue_out": sum((p.remaining for p in overdue.filter(direction="out")), Decimal(0)),
            "until": today + timedelta(days=30),
        }
    )
