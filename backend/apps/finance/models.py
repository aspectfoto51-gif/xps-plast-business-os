"""Управленческие финансы (раздел 09 ТЗ). Данные управленческие, не заменяют регламентированный учёт."""

from decimal import Decimal

from django.db import models

from apps.core.models import OrgModel


class Account(OrgModel):
    class Kind(models.TextChoices):
        BANK = "bank", "Банк"
        CASH = "cash", "Касса"

    name = models.CharField("Название", max_length=100)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.BANK)
    currency = models.CharField(max_length=3, default="RUB")
    opening_balance = models.DecimalField("Начальный остаток", max_digits=18, decimal_places=2, default=0)
    opening_date = models.DateField("Дата начального остатка")

    class Meta:
        verbose_name = "Денежный счёт"
        verbose_name_plural = "Денежные счета"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Category(OrgModel):
    class Direction(models.TextChoices):
        INCOME = "in", "Поступление"
        EXPENSE = "out", "Выплата"

    class Group(models.TextChoices):
        """Как статья попадает в управленческий P&L. Статьи «не в P&L» видны только в ДДС."""

        REVENUE = "revenue", "Выручка (по отгрузке, в P&L не из платежей)"
        COGS = "cogs", "Прямые затраты на производство"
        INVENTORY = "inventory", "Закупка сырья (в P&L через списание)"
        OPEX = "opex", "Операционные расходы"
        OTHER_INCOME = "other_income", "Прочие доходы"
        OTHER_EXPENSE = "other_expense", "Прочие расходы"
        TAX = "tax", "Налоги"
        INTEREST = "interest", "Проценты"
        CAPEX = "capex", "Капвложения (только ДДС)"
        FINANCING = "financing", "Кредиты и займы, тело (только ДДС)"
        VAT = "vat", "НДС (только ДДС)"
        OWNER = "owner", "Вложения/выплаты собственников (только ДДС)"

    PNL_EXPENSE = (Group.COGS, Group.OPEX, Group.OTHER_EXPENSE, Group.TAX, Group.INTEREST)

    name = models.CharField("Статья", max_length=100)
    direction = models.CharField(max_length=3, choices=Direction.choices)
    group = models.CharField("Группа", max_length=20, choices=Group.choices)

    class Meta:
        verbose_name = "Статья"
        verbose_name_plural = "Статьи доходов и расходов"
        ordering = ["direction", "name"]

    def __str__(self) -> str:
        return self.name


class PlannedPayment(OrgModel):
    """Плановый платёж / обязательство. Факт погашает остаток, иначе прогноз задвоится."""

    class Status(models.TextChoices):
        OPEN = "open", "Ожидается"
        PARTIAL = "partial", "Частично исполнен"
        PAID = "paid", "Исполнен"
        CANCELLED = "cancelled", "Отменён"

    class Confidence(models.TextChoices):
        CONFIRMED = "confirmed", "Подтверждён"
        PROBABLE = "probable", "Вероятный"

    direction = models.CharField(max_length=3, choices=Category.Direction.choices)
    amount = models.DecimalField("Сумма", max_digits=18, decimal_places=2)
    paid_amount = models.DecimalField("Исполнено", max_digits=18, decimal_places=2, default=0)
    date = models.DateField("Плановая дата")
    original_date = models.DateField("Первоначальная дата", null=True, blank=True)
    account = models.ForeignKey(Account, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    category = models.ForeignKey(Category, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    counterparty = models.CharField("Контрагент", max_length=200, blank=True)
    order = models.ForeignKey(
        "sales.Order", null=True, blank=True, on_delete=models.PROTECT, related_name="planned_payments"
    )
    purchase_order = models.ForeignKey(
        "procurement.PurchaseOrder", null=True, blank=True, on_delete=models.PROTECT, related_name="planned_payments"
    )
    mandatory = models.BooleanField("Обязательный", default=True)
    confidence = models.CharField(max_length=10, choices=Confidence.choices, default=Confidence.CONFIRMED)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    comment = models.TextField(blank=True)

    class Meta:
        verbose_name = "Плановый платёж"
        verbose_name_plural = "Плановые платежи"
        ordering = ["date"]
        indexes = [models.Index(fields=["organization", "status", "date"])]
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name="planned_amount_positive")]

    @property
    def remaining(self) -> Decimal:
        if self.status == self.Status.CANCELLED:
            return Decimal(0)
        return max(self.amount - self.paid_amount, Decimal(0))


class Transaction(OrgModel):
    """Фактическое движение денег. После проведения не редактируется, исправление — сторно."""

    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="transactions")
    date = models.DateField("Дата движения денег")
    direction = models.CharField(max_length=3, choices=Category.Direction.choices)
    amount = models.DecimalField("Сумма", max_digits=18, decimal_places=2)
    category = models.ForeignKey(Category, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    counterparty = models.CharField("Контрагент", max_length=200, blank=True)
    order = models.ForeignKey(
        "sales.Order", null=True, blank=True, on_delete=models.PROTECT, related_name="transactions"
    )
    purchase_order = models.ForeignKey(
        "procurement.PurchaseOrder", null=True, blank=True, on_delete=models.PROTECT, related_name="transactions"
    )
    planned_payment = models.ForeignKey(
        PlannedPayment, null=True, blank=True, on_delete=models.PROTECT, related_name="transactions"
    )
    transfer_pair = models.OneToOneField("self", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    reversal_of = models.OneToOneField(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversed_by"
    )
    comment = models.TextField(blank=True)
    import_hash = models.CharField(max_length=64, blank=True, db_index=True)

    class Meta:
        verbose_name = "Операция"
        verbose_name_plural = "Операции"
        ordering = ["-date", "-created_at"]
        indexes = [models.Index(fields=["organization", "date"])]
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name="transaction_amount_positive")]

    @property
    def is_transfer(self) -> bool:
        return self.transfer_pair_id is not None

    @property
    def signed(self) -> Decimal:
        return self.amount if self.direction == Category.Direction.INCOME else -self.amount


class Budget(OrgModel):
    month = models.DateField("Месяц (первое число)")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="+")
    amount = models.DecimalField(max_digits=18, decimal_places=2)

    class Meta:
        verbose_name = "Бюджет"
        verbose_name_plural = "Бюджеты"
        constraints = [models.UniqueConstraint(fields=["organization", "month", "category"], name="uniq_budget")]


DEFAULT_CATEGORIES = [
    ("Оплата от покупателей", "in", "revenue"),
    ("Прочие поступления", "in", "other_income"),
    ("Получение кредита/займа", "in", "financing"),
    ("Вложения собственников", "in", "owner"),
    ("Сырьё и материалы", "out", "inventory"),
    ("Зарплата производства", "out", "cogs"),
    ("Электроэнергия цеха", "out", "cogs"),
    ("Зарплата офиса", "out", "opex"),
    ("Аренда", "out", "opex"),
    ("Реклама", "out", "opex"),
    ("Логистика", "out", "opex"),
    ("Связь и ПО", "out", "opex"),
    ("Оборудование", "out", "capex"),
    ("Налоги", "out", "tax"),
    ("НДС к уплате", "out", "vat"),
    ("Проценты по кредитам", "out", "interest"),
    ("Погашение тела кредита", "out", "financing"),
    ("Выплаты собственникам", "out", "owner"),
    ("Прочие расходы", "out", "other_expense"),
]
