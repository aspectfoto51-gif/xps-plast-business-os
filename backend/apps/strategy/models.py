from django.conf import settings
from django.db import models

from apps.core.models import OrgModel


class Priority(models.TextChoices):
    P1 = "P1", "P1 — критичный"
    P2 = "P2", "P2 — высокий"
    P3 = "P3", "P3 — обычный"
    P4 = "P4", "P4 — низкий"


class Goal(OrgModel):
    class Status(models.TextChoices):
        PLANNED = "planned", "Запланирована"
        IN_PROGRESS = "in_progress", "В работе"
        DONE = "done", "Достигнута"
        ON_HOLD = "on_hold", "Отложена"
        CANCELLED = "cancelled", "Отменена"

    class Level(models.TextChoices):
        YEAR = "year", "Годовая цель"
        QUARTER = "quarter", "Квартальный этап"
        PROJECT = "project", "Проект"

    class Direction(models.TextChoices):
        INCREASE = "increase", "Рост"
        DECREASE = "decrease", "Снижение"

    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    level = models.CharField("Уровень", max_length=20, choices=Level.choices, default=Level.YEAR)
    title = models.CharField("Название", max_length=300)
    description = models.TextField("Описание", blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="owned_goals")
    contributors = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="contributed_goals")
    start_date = models.DateField("Начало", null=True, blank=True)
    target_date = models.DateField("Целевая дата", null=True, blank=True)
    priority = models.CharField(max_length=2, choices=Priority.choices, default=Priority.P2)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PLANNED)
    # KPI
    kpi_name = models.CharField("Показатель", max_length=200, blank=True)
    unit = models.CharField("Единица", max_length=20, blank=True)
    direction = models.CharField(max_length=10, choices=Direction.choices, default=Direction.INCREASE)
    base_value = models.DecimalField("Базовое значение", max_digits=18, decimal_places=2, null=True, blank=True)
    target_value = models.DecimalField("Целевое значение", max_digits=18, decimal_places=2, null=True, blank=True)
    fact_source = models.CharField("Источник факта", max_length=200, blank=True)
    plan_version = models.PositiveIntegerField(default=1)

    class Meta:
        verbose_name = "Цель"
        verbose_name_plural = "Цели"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(start_date__isnull=True)
                | models.Q(target_date__isnull=True)
                | models.Q(start_date__lte=models.F("target_date")),
                name="goal_start_before_target",
            )
        ]
        indexes = [models.Index(fields=["organization", "status", "target_date"])]

    def __str__(self) -> str:
        return self.title


class GoalVersion(models.Model):
    """Зафиксированная версия плана цели. Предыдущие версии остаются доступны."""

    goal = models.ForeignKey(Goal, on_delete=models.PROTECT, related_name="versions")
    number = models.PositiveIntegerField()
    target_value = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    target_date = models.DateField(null=True, blank=True)
    base_value = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    comment = models.TextField(blank=True)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-number"]
        constraints = [models.UniqueConstraint(fields=["goal", "number"], name="uniq_goal_version")]


class KpiValue(OrgModel):
    """Измерение показателя цели: факт, план или прогноз за период, с источником."""

    class Kind(models.TextChoices):
        FACT = "fact", "Факт"
        PLAN = "plan", "План"
        FORECAST = "forecast", "Прогноз"

    goal = models.ForeignKey(Goal, on_delete=models.PROTECT, related_name="kpi_values")
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.FACT)
    period_start = models.DateField()
    period_end = models.DateField()
    value = models.DecimalField(max_digits=18, decimal_places=2)
    source = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-period_end"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(period_start__lte=models.F("period_end")), name="kpi_period_valid"
            )
        ]
