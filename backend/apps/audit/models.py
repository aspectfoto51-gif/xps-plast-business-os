import uuid

from django.conf import settings
from django.db import models


class AuditEvent(models.Model):
    """Неизменяемый журнал действий. Через приложение не редактируется и не удаляется."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    acting_role = models.CharField(max_length=50, blank=True)
    entity_type = models.CharField(max_length=50)
    entity_id = models.UUIDField()
    entity_label = models.CharField(max_length=300, blank=True)
    action = models.CharField(max_length=50)
    changes = models.JSONField(default=dict)
    reason = models.TextField(blank=True)
    request_id = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Событие аудита"
        verbose_name_plural = "Журнал аудита"
        indexes = [
            models.Index(fields=["organization", "entity_type", "entity_id"]),
            models.Index(fields=["organization", "created_at"]),
        ]
        ordering = ["-created_at"]
