import logging

from celery import shared_task
from django.db import transaction
from django.utils import timezone

from .models import OutboxEvent

logger = logging.getLogger(__name__)

HANDLERS: dict[str, list] = {}


def handler(event_type: str):
    def deco(fn):
        HANDLERS.setdefault(event_type, []).append(fn)
        return fn

    return deco


@shared_task
def process_outbox(batch: int = 100) -> int:
    """Обрабатывает необработанные события outbox. Потеря очереди Redis не теряет события."""
    processed = 0
    with transaction.atomic():
        events = list(
            OutboxEvent.objects.select_for_update(skip_locked=True)
            .filter(processed_at__isnull=True, attempts__lt=10)
            .order_by("created_at")[:batch]
        )
        for event in events:
            try:
                with transaction.atomic():
                    for fn in HANDLERS.get(event.event_type, []):
                        fn(event)
                event.processed_at = timezone.now()
                processed += 1
            except Exception as exc:  # noqa: BLE001 — ошибку сохраняем и повторяем позже
                logger.exception("Ошибка обработки события %s", event.pk)
                event.attempts += 1
                event.last_error = str(exc)[:2000]
            event.save(update_fields=["processed_at", "attempts", "last_error"])
    return processed
