from django.conf import settings
from django.db import models

from apps.core.models import OrgModel


class Signal(OrgModel):
    """Бизнес-риск. Прочтение уведомления его не закрывает: риск закрывается, когда условие ушло,
    или вручную с обоснованием."""

    class Level(models.TextChoices):
        INFO = "info", "Информация"
        WARNING = "warning", "Внимание"
        CRITICAL = "critical", "Критично"

    class Status(models.TextChoices):
        OPEN = "open", "Активен"
        RESOLVED = "resolved", "Условие устранено"
        DISMISSED = "dismissed", "Закрыт вручную"

    rule = models.CharField(max_length=50)
    key = models.CharField(max_length=200)
    level = models.CharField(max_length=10, choices=Level.choices)
    title = models.CharField(max_length=200)
    message = models.TextField()
    formula = models.TextField(blank=True)
    values = models.JSONField(default=dict, blank=True)
    link = models.CharField(max_length=200, blank=True)
    audience = models.CharField("Право получателей", max_length=50)
    responsible = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    first_seen = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField()
    calculated_on = models.DateField()
    occurrences = models.PositiveIntegerField(default=1)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    resolution = models.TextField(blank=True)

    class Meta:
        ordering = ["-last_seen"]
        constraints = [models.UniqueConstraint(fields=["organization", "key"], name="uniq_signal_key")]
        indexes = [models.Index(fields=["organization", "status", "level"])]

    def __str__(self) -> str:
        return self.title
