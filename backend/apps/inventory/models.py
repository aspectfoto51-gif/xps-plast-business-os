from django.db import models

from apps.core.models import OrgModel


class Warehouse(OrgModel):
    name = models.CharField("Название", max_length=100)

    class Meta:
        verbose_name = "Склад"
        verbose_name_plural = "Склады"

    def __str__(self) -> str:
        return self.name


class StockMovement(OrgModel):
    """Неизменяемый журнал движений. После проведения исправление только сторно."""

    class Kind(models.TextChoices):
        RECEIPT = "receipt", "Приход"
        ISSUE = "issue", "Выдача в производство"
        RETURN = "return", "Возврат"
        SCRAP = "scrap", "Списание брака"
        ADJUSTMENT = "adjustment", "Инвентаризация"
        TRANSFER_OUT = "transfer_out", "Перемещение (расход)"
        TRANSFER_IN = "transfer_in", "Перемещение (приход)"
        REVERSAL = "reversal", "Сторно"

    class Status(models.TextChoices):
        DRAFT = "draft", "Черновик"
        POSTED = "posted", "Проведено"

    INCOMING = {Kind.RECEIPT, Kind.RETURN, Kind.TRANSFER_IN}
    OUTGOING = {Kind.ISSUE, Kind.SCRAP, Kind.TRANSFER_OUT}

    material = models.ForeignKey("catalog.Material", on_delete=models.PROTECT, related_name="movements")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="movements")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    delta = models.DecimalField("Изменение остатка", max_digits=18, decimal_places=4)
    unit_cost = models.DecimalField("Цена за ед.", max_digits=18, decimal_places=2, null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    posted_at = models.DateTimeField(null=True, blank=True)
    reversal_of = models.OneToOneField(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversed_by"
    )
    production_job = models.ForeignKey(
        "production.ProductionJob", null=True, blank=True, on_delete=models.PROTECT, related_name="movements"
    )
    purchase_item = models.ForeignKey(
        "procurement.PurchaseItem", null=True, blank=True, on_delete=models.PROTECT, related_name="movements"
    )
    comment = models.TextField(blank=True)

    class Meta:
        verbose_name = "Движение"
        verbose_name_plural = "Движения склада"
        indexes = [models.Index(fields=["material", "warehouse", "status"])]
        constraints = [models.CheckConstraint(condition=~models.Q(delta=0), name="movement_nonzero")]


class Reservation(OrgModel):
    class Status(models.TextChoices):
        ACTIVE = "active", "Активен"
        RELEASED = "released", "Снят"
        CONSUMED = "consumed", "Израсходован"

    material = models.ForeignKey("catalog.Material", on_delete=models.PROTECT, related_name="reservations")
    production_job = models.ForeignKey(
        "production.ProductionJob", on_delete=models.PROTECT, related_name="reservations"
    )
    quantity = models.DecimalField(max_digits=18, decimal_places=4)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="reservation_positive"),
            models.UniqueConstraint(
                fields=["production_job", "material"],
                condition=models.Q(status="active"),
                name="uniq_active_reservation",
            ),
        ]
