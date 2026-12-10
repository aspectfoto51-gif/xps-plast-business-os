from django.db import models

from apps.core.models import OrgModel


class Supplier(OrgModel):
    name = models.CharField("Название", max_length=200)
    inn = models.CharField("ИНН", max_length=12, blank=True)
    contact_person = models.CharField("Контакт", max_length=200, blank=True)
    phone = models.CharField("Телефон", max_length=50, blank=True)
    email = models.EmailField(blank=True)
    terms = models.TextField("Условия", blank=True)
    lead_time_days = models.PositiveIntegerField("Срок поставки, дн.", default=7)
    notes = models.TextField(blank=True)

    class Meta:
        verbose_name = "Поставщик"
        verbose_name_plural = "Поставщики"

    def __str__(self) -> str:
        return self.name


class SupplierPrice(OrgModel):
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="prices")
    material = models.ForeignKey("catalog.Material", on_delete=models.PROTECT, related_name="supplier_prices")
    price = models.DecimalField(max_digits=18, decimal_places=2)
    min_batch = models.DecimalField("Мин. партия", max_digits=18, decimal_places=4, default=0)
    valid_from = models.DateField()

    class Meta:
        verbose_name = "Цена поставщика"
        verbose_name_plural = "Прайс поставщиков"
        ordering = ["-valid_from"]


class PurchaseOrder(OrgModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Черновик"
        APPROVED = "approved", "Согласован"
        ORDERED = "ordered", "Заказан"
        PARTIAL = "partially_received", "Частично получен"
        RECEIVED = "received", "Получен"
        CLOSED = "closed", "Закрыт"
        CANCELLED = "cancelled", "Отменён"

    OPEN = (Status.APPROVED, Status.ORDERED, Status.PARTIAL)

    number = models.PositiveIntegerField(editable=False)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="orders")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    order_date = models.DateField("Дата заказа", null=True, blank=True)
    expected_date = models.DateField("Ожидаемая дата прихода", null=True, blank=True)
    payment_date = models.DateField("Плановая дата оплаты", null=True, blank=True)
    currency = models.CharField(max_length=3, default="RUB")
    rate = models.DecimalField("Курс", max_digits=12, decimal_places=4, default=1)
    comment = models.TextField(blank=True)
    cancel_reason = models.TextField(blank=True)

    class Meta:
        verbose_name = "Закупочный заказ"
        verbose_name_plural = "Закупочные заказы"
        constraints = [models.UniqueConstraint(fields=["organization", "number"], name="uniq_po_number")]

    def __str__(self) -> str:
        return f"Закупка №{self.number}"


class PurchaseItem(models.Model):
    order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name="items")
    material = models.ForeignKey("catalog.Material", on_delete=models.PROTECT, related_name="+")
    quantity = models.DecimalField(max_digits=18, decimal_places=4)
    price = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    received_quantity = models.DecimalField(max_digits=18, decimal_places=4, default=0)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(quantity__gt=0), name="po_item_positive")]

    @property
    def remaining(self):
        return max(self.quantity - self.received_quantity, 0)
