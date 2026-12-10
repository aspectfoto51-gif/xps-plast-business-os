from decimal import Decimal
from uuid import UUID

from django.db import models

from .models import AuditEvent

SKIP_FIELDS = {"password", "updated_at", "created_at", "version", "updated_by", "created_by"}


def _plain(value):
    if isinstance(value, (UUID, Decimal)):
        return str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def snapshot(obj: models.Model) -> dict:
    data = {}
    for f in obj._meta.concrete_fields:
        if f.name in SKIP_FIELDS:
            continue
        data[f.name] = _plain(getattr(obj, f.attname))
    return data


def diff(before: dict | None, after: dict | None) -> dict:
    before, after = before or {}, after or {}
    keys = set(before) | set(after)
    return {k: {"before": before.get(k), "after": after.get(k)} for k in sorted(keys) if before.get(k) != after.get(k)}


def record(request, obj, action: str, before: dict | None = None, after: dict | None = None, reason: str = ""):
    user = getattr(request, "user", None)
    return AuditEvent.objects.create(
        organization_id=obj.organization_id,
        actor=user if user and user.is_authenticated else None,
        acting_role=(request.headers.get("X-Acting-Role", "") if request else "")[:50],
        entity_type=obj._meta.model_name,
        entity_id=obj.pk,
        entity_label=str(obj)[:300],
        action=action,
        changes=diff(before, after),
        reason=reason or "",
        request_id=getattr(request, "request_id", "") or "",
    )
