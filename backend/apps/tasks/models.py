import uuid

from django.conf import settings
from django.db import models

from apps.core.models import OrgModel
from apps.strategy.models import Priority


class Task(OrgModel):
    class Type(models.TextChoices):
        STRATEGIC = "strategic", "Стратегическая"
        PERSONAL = "personal", "Личная"
        DEPARTMENT = "department", "Отдела"
        CROSS = "cross", "Межотдельская"

    class Status(models.TextChoices):
        TODO = "todo", "К выполнению"
        IN_PROGRESS = "in_progress", "В работе"
        REVIEW = "review", "На проверке"
        DONE = "done", "Готово"
        POSTPONED = "postponed", "Отложено"
        CANCELLED = "cancelled", "Отменено"

    number = models.PositiveIntegerField(editable=False)
    title = models.CharField("Название", max_length=300)
    description = models.TextField("Описание", blank=True)
    type = models.CharField(max_length=20, choices=Type.choices, default=Type.DEPARTMENT)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="subtasks")
    goal = models.ForeignKey("strategy.Goal", null=True, blank=True, on_delete=models.PROTECT, related_name="tasks")
    initiator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="initiated_tasks")
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="assigned_tasks"
    )
    watchers = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="watched_tasks")
    department = models.ForeignKey(
        "identity.Department", null=True, blank=True, on_delete=models.PROTECT, related_name="tasks"
    )
    priority = models.CharField(max_length=2, choices=Priority.choices, default=Priority.P3)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.TODO)
    planned_start = models.DateField("План начала", null=True, blank=True)
    planned_end = models.DateField("Срок", null=True, blank=True)
    actual_start = models.DateTimeField(null=True, blank=True)
    actual_end = models.DateTimeField(null=True, blank=True)
    estimate_hours = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    weight = models.DecimalField(max_digits=8, decimal_places=2, default=1)
    checklist = models.JSONField(default=list, blank=True)  # [{"text": str, "done": bool}]
    labels = models.JSONField(default=list, blank=True)
    cancel_reason = models.TextField(blank=True)

    class Meta:
        verbose_name = "Задача"
        verbose_name_plural = "Задачи"
        constraints = [
            models.UniqueConstraint(fields=["organization", "number"], name="uniq_task_number"),
            models.CheckConstraint(
                condition=models.Q(planned_start__isnull=True)
                | models.Q(planned_end__isnull=True)
                | models.Q(planned_start__lte=models.F("planned_end")),
                name="task_start_before_end",
            ),
            models.CheckConstraint(condition=models.Q(weight__gt=0), name="task_weight_positive"),
        ]
        indexes = [
            models.Index(fields=["organization", "status", "planned_end"]),
            models.Index(fields=["assignee", "planned_end"]),
        ]

    def __str__(self) -> str:
        return f"#{self.number} {self.title}"

    @property
    def is_closed(self) -> bool:
        return self.status in (self.Status.DONE, self.Status.CANCELLED)


class TaskDependency(models.Model):
    """Связь Finish-to-Start с лагом в рабочих днях. Циклы запрещены сервисом."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    predecessor = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="successor_links")
    successor = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="predecessor_links")
    lag_days = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["predecessor", "successor"], name="uniq_task_dependency"),
            models.CheckConstraint(condition=~models.Q(predecessor=models.F("successor")), name="no_self_dependency"),
        ]


class TaskComment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


class Holiday(models.Model):
    """Производственный календарь: праздники и перенесённые рабочие дни (задаёт администратор)."""

    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    date = models.DateField()
    is_working = models.BooleanField("Рабочий день (перенос)", default=False)
    name = models.CharField(max_length=100, blank=True)

    class Meta:
        verbose_name = "День календаря"
        verbose_name_plural = "Производственный календарь"
        constraints = [models.UniqueConstraint(fields=["organization", "date"], name="uniq_holiday")]
