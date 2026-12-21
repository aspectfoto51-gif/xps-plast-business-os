from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db import models

from apps.core.models import OrgModel

Q2 = Decimal("0.01")


class Customer(OrgModel):
    class Kind(models.TextChoices):
        COMPANY = "company", "Организация"
        PERSON = "person", "Физлицо"

    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.COMPANY)
    name = models.CharField("Название / ФИО", max_length=300)
    inn = models.CharField("ИНН", max_length=12, blank=True)
    phone = models.CharField("Телефон", max_length=50, blank=True)
    email = models.EmailField(blank=True)
    source = models.CharField("Источник", max_length=100, blank=True)
    manager = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    notes = models.TextField(blank=True)

    class Meta:
        verbose_name = "Клиент"
        verbose_name_plural = "Клиенты"
        indexes = [models.Index(fields=["organization", "phone"]), models.Index(fields=["organization", "email"])]

    def __str__(self) -> str:
        return self.name


class Contact(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="contacts")
    name = models.CharField(max_length=200)
    position = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=50, blank=True)
    email = models.EmailField(blank=True)


class Interaction(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="interactions")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class Deal(OrgModel):
    class Status(models.TextChoices):
        LEAD = "lead", "Новый лид"
        NEGOTIATION = "negotiation", "Переговоры"
        PROPOSAL = "proposal", "Предложение"
        APPROVAL = "approval", "Согласование"
        WON = "won", "Выиграна"
        LOST = "lost", "Проиграна"

    OPEN = (Status.LEAD, Status.NEGOTIATION, Status.PROPOSAL, Status.APPROVAL)

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="deals")
    title = models.CharField(max_length=300)
    product_type = models.ForeignKey(
        "catalog.ProductType", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    area_m2 = models.DecimalField("Ориентировочная площадь, м²", max_digits=18, decimal_places=2, null=True, blank=True)
    amount = models.DecimalField("Сумма, ₽", max_digits=18, decimal_places=2, null=True, blank=True)
    probability = models.PositiveSmallIntegerField("Вероятность, %", default=20)
    expected_confirm_date = models.DateField(null=True, blank=True)
    expected_production_date = models.DateField(null=True, blank=True)
    next_step = models.CharField("Следующий шаг", max_length=300, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.LEAD)
    lost_reason = models.TextField(blank=True)
    manager = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Сделка"
        verbose_name_plural = "Сделки"
        constraints = [models.CheckConstraint(condition=models.Q(probability__lte=100), name="deal_probability")]

    def __str__(self) -> str:
        return self.title


class Order(OrgModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Черновик"
        AGREED = "agreed", "Согласован"
        SUBMITTED = "submitted", "Передан в производство"
        ACCEPTED = "accepted", "Принят производством"
        IN_PRODUCTION = "in_production", "Изготовление"
        READY = "ready", "Готов"
        SHIPPED = "shipped", "Отгружен"
        CLOSED = "closed", "Закрыт"
        CANCELLED = "cancelled", "Отменён"
        PAUSED = "paused", "Приостановлен"

    class Payment(models.TextChoices):
        UNPAID = "unpaid", "Не оплачен"
        PARTIAL = "partial", "Частично"
        PAID = "paid", "Оплачен"
        REFUND = "refund", "Возврат"

    class Vat(models.TextChoices):
        NONE = "none", "Без НДС"
        INCLUDED = "included", "НДС в сумме"
        ON_TOP = "on_top", "НДС сверху"

    EDITABLE = (Status.DRAFT, Status.AGREED)
    ACTIVE = (Status.SUBMITTED, Status.ACCEPTED, Status.IN_PRODUCTION, Status.READY)

    number = models.CharField(max_length=20, editable=False)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="orders")
    deal = models.ForeignKey(Deal, null=True, blank=True, on_delete=models.SET_NULL, related_name="orders")
    manager = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    payment_status = models.CharField(max_length=10, choices=Payment.choices, default=Payment.UNPAID)
    paid_amount = models.DecimalField("Оплачено, ₽", max_digits=18, decimal_places=2, default=0)
    vat_mode = models.CharField(max_length=10, choices=Vat.choices, default=Vat.NONE)
    vat_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    discount_amount = models.DecimalField("Скидка, ₽", max_digits=18, decimal_places=2, default=0)
    services_amount = models.DecimalField("Доп. услуги, ₽", max_digits=18, decimal_places=2, default=0)
    due_date = models.DateField("Обещанный срок готовности", null=True, blank=True)
    payment_terms = models.CharField("Условия оплаты", max_length=300, blank=True)
    shipment_plan = models.CharField("План отгрузки", max_length=300, blank=True)
    comment = models.TextField(blank=True)
    spec_version = models.PositiveIntegerField(default=1)
    submitted_at = models.DateTimeField(null=True, blank=True)
    shipped_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.TextField(blank=True)

    class Meta:
        verbose_name = "Заказ"
        verbose_name_plural = "Заказы"
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="uniq_order_number")]
        indexes = [models.Index(fields=["organization", "status", "due_date"])]

    def __str__(self) -> str:
        return f"Заказ {self.number}"

    def totals(self) -> dict:
        items = list(self.items.all())
        area = sum((i.area_m2 for i in items), Decimal(0))
        subtotal = sum((i.amount for i in items), Decimal(0))
        cutting = sum((i.cutting_amount for i in items), Decimal(0))
        inserts = sum((i.inserts_amount for i in items), Decimal(0))
        total = subtotal - self.discount_amount + self.services_amount
        if self.vat_mode == self.Vat.INCLUDED:
            vat = total * self.vat_rate / (100 + self.vat_rate)
            grand = total
        elif self.vat_mode == self.Vat.ON_TOP:
            vat = total * self.vat_rate / 100
            grand = total + vat
        else:
            vat, grand = Decimal(0), total
        q = lambda v: v.quantize(Q2, rounding=ROUND_HALF_UP)  # noqa: E731
        return {
            "area_m2": area.quantize(Decimal("0.0001")),
            "subtotal": q(subtotal),
            "cutting": q(cutting),
            "inserts": q(inserts),
            "total": q(total),
            "vat": q(vat),
            "grand_total": q(grand),
            "net_revenue": q(grand - vat),
        }


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product_type = models.ForeignKey("catalog.ProductType", on_delete=models.PROTECT, related_name="+")
    length_mm = models.PositiveIntegerField()
    width_mm = models.PositiveIntegerField()
    thickness_mm = models.PositiveIntegerField(null=True, blank=True)
    color = models.CharField("Цвет / RAL", max_length=50, blank=True)
    quantity = models.PositiveIntegerField()
    price_per_m2 = models.DecimalField(max_digits=18, decimal_places=2)
    inserts = models.CharField("Закладные", max_length=300, blank=True)
    cuts_count = models.PositiveIntegerField("Резов всего, шт", default=0)
    cutting_price = models.DecimalField("Цена одного реза, ₽", max_digits=18, decimal_places=2, default=0)
    inserts_count = models.PositiveIntegerField("Закладных всего, шт", default=0)
    inserts_price = models.DecimalField("Цена одной закладной, ₽", max_digits=18, decimal_places=2, default=0)
    note = models.CharField(max_length=300, blank=True)
    exception_approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(quantity__gt=0), name="order_item_qty")]

    @property
    def area_m2(self) -> Decimal:
        """Площадь позиции = длина мм × ширина мм × количество / 1 000 000."""
        return Decimal(self.length_mm) * Decimal(self.width_mm) * Decimal(self.quantity) / Decimal(1_000_000)

    @property
    def panels_amount(self) -> Decimal:
        return self.area_m2 * self.price_per_m2

    @property
    def cutting_amount(self) -> Decimal:
        """Раскрой: общее число резов по позиции × цена реза."""
        return self.cutting_price * self.cuts_count

    @property
    def inserts_amount(self) -> Decimal:
        return self.inserts_price * self.inserts_count

    @property
    def extras_amount(self) -> Decimal:
        return self.cutting_amount + self.inserts_amount

    @property
    def amount(self) -> Decimal:
        return self.panels_amount + self.extras_amount

    def dimension_problems(self) -> list[str]:
        return self.product_type.check_dimensions(self.length_mm, self.width_mm, self.thickness_mm)


class OrderVersion(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="versions")
    number = models.PositiveIntegerField()
    snapshot = models.JSONField()
    reason = models.TextField(blank=True)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-number"]
        constraints = [models.UniqueConstraint(fields=["order", "number"], name="uniq_order_version")]
