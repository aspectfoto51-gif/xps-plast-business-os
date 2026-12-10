from .models import Notification


def notify(user, *, kind: str, title: str, dedup_key: str, body: str = "", level: str = "info", entity=None):
    """Создаёт уведомление; повтор с тем же ключом дубликат не создаёт."""
    if user is None or not user.is_active:
        return None
    obj, created = Notification.objects.get_or_create(
        user=user,
        dedup_key=dedup_key,
        defaults={
            "organization_id": user.organization_id,
            "kind": kind,
            "level": level,
            "title": title[:200],
            "body": body,
            "entity_type": entity._meta.model_name if entity is not None else "",
            "entity_id": entity.pk if entity is not None else None,
        },
    )
    if created:
        from .delivery import enqueue

        enqueue(obj)
    return obj
