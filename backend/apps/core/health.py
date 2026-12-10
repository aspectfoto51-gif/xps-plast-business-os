"""Проверка состояния для мониторинга (Yandex Monitoring / внешний пинг): база, очередь, outbox."""

import os
from datetime import datetime, timedelta

from django.conf import settings
from django.db import connection
from django.http import JsonResponse
from django.utils import timezone

OUTBOX_LAG_WARN = timedelta(minutes=10)
BACKUP_MAX_AGE = timedelta(hours=26)  # RPO ≤ 24 ч + запас на длительность копии


def healthz(request):
    """Лёгкая проверка: приложение отвечает и видит базу. 503 — если база недоступна."""
    try:
        with connection.cursor() as c:
            c.execute("SELECT 1")
    except Exception:  # noqa: BLE001
        return JsonResponse({"status": "error", "db": "unavailable"}, status=503)
    return JsonResponse({"status": "ok"})


def readiness(request):
    """Подробная проверка для мониторинга: БД, Redis, отставание outbox, ошибки событий."""
    from .models import OutboxEvent

    out, ok = {}, True
    try:
        with connection.cursor() as c:
            c.execute("SELECT 1")
        out["db"] = "ok"
    except Exception:  # noqa: BLE001
        return JsonResponse({"status": "error", "db": "unavailable"}, status=503)
    try:
        import redis

        redis.Redis.from_url(settings.CELERY_BROKER_URL, socket_timeout=2).ping()
        out["redis"] = "ok"
    except Exception:  # noqa: BLE001
        out["redis"] = "unavailable"
        ok = False
    pending = OutboxEvent.objects.filter(processed_at__isnull=True, attempts__lt=10)
    oldest = pending.order_by("created_at").values_list("created_at", flat=True).first()
    lag = (timezone.now() - oldest) if oldest else timedelta(0)
    out["outbox_pending"] = pending.count()
    out["outbox_lag_seconds"] = int(lag.total_seconds())
    out["outbox_failed"] = OutboxEvent.objects.filter(processed_at__isnull=True, attempts__gte=10).count()
    if lag > OUTBOX_LAG_WARN or out["outbox_failed"]:
        ok = False
    status_file = os.environ.get("BACKUP_STATUS_FILE", "")
    if status_file:  # отметку пишет контейнер backup после удачной копии
        try:
            with open(status_file) as f:
                last = datetime.fromisoformat(f.read().strip().replace("Z", "+00:00"))
            age = timezone.now() - last
            out["backup_age_hours"] = round(age.total_seconds() / 3600, 1)
            if age > BACKUP_MAX_AGE:
                ok = False
        except (OSError, ValueError):
            out["backup_age_hours"] = None
            ok = False
    out["status"] = "ok" if ok else "degraded"
    return JsonResponse(out, status=200 if ok else 503)
