from django.db import transaction

from .models import OutboxEvent


def emit(organization, event_type: str, entity, payload: dict | None = None) -> OutboxEvent:
    """Создаёт событие outbox в текущей транзакции. Обработчик в фоне идемпотентен."""
    assert transaction.get_connection().in_atomic_block, "emit() вызывается только внутри транзакции"
    return OutboxEvent.objects.create(
        organization=organization,
        event_type=event_type,
        entity_type=entity._meta.model_name,
        entity_id=entity.pk,
        payload=payload or {},
    )
