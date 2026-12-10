import uuid

from django.conf import settings
from django.db import models


class TimeStampedModel(models.Model):
    """Базовая модель: UUID, время в UTC, автор изменений, версия для оптимистической блокировки."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    version = models.PositiveIntegerField(default=1)

    class Meta:
        abstract = True


class OrgModel(TimeStampedModel):
    """Бизнес-сущность, принадлежащая организации. Удаление заменено архивированием."""

    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        abstract = True


class OutboxEvent(models.Model):
    """Transactional outbox: событие пишется в той же транзакции, что и бизнес-изменение."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    event_type = models.CharField(max_length=100)
    entity_type = models.CharField(max_length=50)
    entity_id = models.UUIDField()
    payload = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    last_error = models.TextField(blank=True)

    class Meta:
        indexes = [models.Index(fields=["processed_at", "created_at"])]

    def __str__(self) -> str:
        return f"{self.event_type} {self.entity_type}:{self.entity_id}"


class IdempotencyRecord(models.Model):
    """Ключ идемпотентности для командных endpoints с побочными эффектами."""

    organization = models.ForeignKey("identity.Organization", on_delete=models.PROTECT, related_name="+")
    key = models.CharField(max_length=128)
    operation = models.CharField(max_length=100)
    request_hash = models.CharField(max_length=64)
    response_status = models.PositiveSmallIntegerField()
    response_body = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "operation", "key"], name="uniq_idempotency_key")
        ]
