from django.conf import settings
from django.db import models

from apps.core.models import OrgModel


class Resource(OrgModel):
    """Линия/пресс или агрегированная мощность цеха."""

    name = models.CharField("Название", max_length=100)
    hours_per_shift = models.DecimalField("Часов в смене", max_digits=5, decimal_places=2, default=8)
    shifts_per_day = models.PositiveSmallIntegerField("Смен в день", default=1)
    efficiency = models.DecimalField("Коэффициент", max_digits=4, decimal_places=2, default=1)

    class Meta:
        verbose_name = "Ресурс (линия)"
        verbose_name_plural = "Ресурсы (линии)"

    def __str__(self) -> str:
        return self.name

    @property
    def hours_per_day(self):
        return self.hours_per_shift * self.shifts_per_day * self.efficiency


class CapacityNorm(OrgModel):
    """Норматив выработки по фактическим замерам: м² в час для типа панели и диапазона толщин."""

    resource = models.ForeignKey(Resource, on_delete=models.PROTECT, related_name="norms")
    product_type = models.ForeignKey("catalog.ProductType", on_delete=models.PROTECT, related_name="norms")
    thickness_min_mm = models.PositiveIntegerField(default=0)
    thickness_max_mm = models.PositiveIntegerField(default=1000)
    m2_per_hour = models.DecimalField("м² в час", max_digits=10, decimal_places=3)
    setup_hours = models.DecimalField("Часы на переналадку/партию", max_digits=6, decimal_places=2, default=0)

    class Meta:
        verbose_name = "Норматив выработки"
        verbose_name_plural = "Нормативы выработки"


class Downtime(OrgModel):
    resource = models.ForeignKey(Resource, on_delete=models.PROTECT, related_name="downtimes")
    date = models.DateField()
    hours = models.DecimalField(max_digits=5, decimal_places=2)
    reason = models.CharField(max_length=200)

    class Meta:
        verbose_name = "Простой"
        verbose_name_plural = "Простои"


class ProductionJob(OrgModel):
    class Status(models.TextChoices):
        QUEUE = "queue", "В очереди"
        ACCEPTED = "accepted", "Принято"
        PLANNED = "planned", "Запланировано"
        IN_PROGRESS = "in_progress", "В работе"
        DONE = "done", "Готово"
        PAUSED = "paused", "Приостановлено"
        CANCELLED = "cancelled", "Отменено"
        RETURNED = "returned", "Возвращено на уточнение"

    ACTIVE = (Status.ACCEPTED, Status.PLANNED, Status.IN_PROGRESS, Status.PAUSED)

    order = models.ForeignKey("sales.Order", on_delete=models.PROTECT, related_name="jobs")
    batch_no = models.PositiveSmallIntegerField(default=1)
    order_version = models.PositiveIntegerField("Версия спецификации")
    resource = models.ForeignKey(Resource, null=True, blank=True, on_delete=models.PROTECT, related_name="jobs")
    responsible = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.QUEUE)
    planned_start = models.DateField(null=True, blank=True)
    planned_end = models.DateField(null=True, blank=True)
    actual_start = models.DateTimeField(null=True, blank=True)
    actual_end = models.DateTimeField(null=True, blank=True)
    started_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    planned_area_m2 = models.DecimalField(max_digits=18, decimal_places=4)
    required_hours = models.DecimalField("Требуемые часы", max_digits=10, decimal_places=2, null=True, blank=True)
    good_output_m2 = models.DecimalField("Годный выпуск, м²", max_digits=18, decimal_places=4, null=True, blank=True)
    scrap_m2 = models.DecimalField("Брак, м²", max_digits=18, decimal_places=4, null=True, blank=True)
    scrap_reason = models.TextField(blank=True)
    return_reason = models.TextField(blank=True)
    override_reason = models.TextField("Причина старта без сырья", blank=True)
    spec_changed = models.BooleanField("Спецификация изменена после принятия", default=False)
    comment = models.TextField(blank=True)

    class Meta:
        verbose_name = "Производственное задание"
        verbose_name_plural = "Производственные задания"
        constraints = [
            models.UniqueConstraint(fields=["order", "batch_no"], name="uniq_job_per_order_batch"),
            models.CheckConstraint(
                condition=models.Q(planned_start__isnull=True)
                | models.Q(planned_end__isnull=True)
                | models.Q(planned_start__lte=models.F("planned_end")),
                name="job_start_before_end",
            ),
        ]
        indexes = [models.Index(fields=["organization", "status", "planned_start"])]

    def __str__(self) -> str:
        return f"Задание по заказу {self.order.number}"


class JobMaterial(models.Model):
    job = models.ForeignKey(ProductionJob, on_delete=models.CASCADE, related_name="materials")
    material = models.ForeignKey("catalog.Material", on_delete=models.PROTECT, related_name="+")
    planned_qty = models.DecimalField(max_digits=18, decimal_places=4)
    actual_qty = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["job", "material"], name="uniq_job_material")]


class JobAllocation(models.Model):
    """Дневная загрузка задания: часы по рабочим дням интервала."""

    job = models.ForeignKey(ProductionJob, on_delete=models.CASCADE, related_name="allocations")
    date = models.DateField()
    hours = models.DecimalField(max_digits=8, decimal_places=2)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["job", "date"], name="uniq_job_day")]
