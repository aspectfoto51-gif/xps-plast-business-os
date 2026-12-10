"""Доставка уведомлений и дайджестов в Telegram: очередь с повторами, тихие часы, скрытие финансов."""

import html
from datetime import timedelta
from zoneinfo import ZoneInfo

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from .models import Delivery, Notification
from .telegram import NotConfigured, SendError, send_message

DEFAULTS = {
    "morning_hour": 9,
    "evening": False,
    "evening_hour": 18,
    "weekly": True,
    "quiet_start": 22,
    "quiet_end": 8,
    "telegram_finance_details": False,
    "telegram_events": True,
}
FINANCE_KINDS = ("signal.cash_gap", "signal.overdue_income", "signal.growth_without_profit", "finance.")


def prefs(user) -> dict:
    return {**DEFAULTS, **(user.notify_settings or {})}


def local_now(user):
    tz = ZoneInfo(user.organization.timezone or "Europe/Moscow") if user.organization_id else ZoneInfo("UTC")
    return timezone.now().astimezone(tz)


def is_quiet(user) -> bool:
    p, h = prefs(user), local_now(user).hour
    qs, qe = int(p["quiet_start"]), int(p["quiet_end"])
    return (h >= qs or h < qe) if qs > qe else (qs <= h < qe)


def link(path: str) -> str:
    return f"{settings.APP_BASE_URL.rstrip('/')}{path}"


def render(n: Notification) -> str:
    p = prefs(n.user)
    title = html.escape(n.title)
    icon = {"critical": "🔴", "warning": "🟡"}.get(n.level, "🔵")
    if n.kind.startswith(FINANCE_KINDS) and not p["telegram_finance_details"]:
        return f"{icon} <b>{title}</b>\nПодробности — в приложении (нужен вход): {link('/notifications')}"
    body = html.escape(n.body or "")
    return f"{icon} <b>{title}</b>\n{body}\n{link('/notifications')}".strip()


def enqueue(n: Notification):
    """Вызывается после создания уведомления. Критичные идут сразу, остальные — вне тихих часов."""
    u = n.user
    if not u.telegram_chat_id or not prefs(u)["telegram_events"]:
        return
    if n.level != "critical" and is_quiet(u):
        return  # попадёт в утренний дайджест
    d = Delivery.objects.create(notification=n, user=u, kind="event")
    from django.db import transaction

    transaction.on_commit(lambda: deliver.delay(d.pk))


@shared_task(bind=True, max_retries=5)
def deliver(self, delivery_id: int):
    d = Delivery.objects.select_related("user", "notification").filter(pk=delivery_id).first()
    if d is None or d.status == Delivery.Status.SENT:
        return
    text = render(d.notification) if d.notification else d.error
    _send(self, d, text)


def _send(task, d: Delivery, text: str):
    d.attempts += 1
    try:
        send_message(d.user.telegram_chat_id, text)
        d.status, d.sent_at, d.error = Delivery.Status.SENT, timezone.now(), ""
        d.save()
    except NotConfigured as e:
        d.status, d.error = Delivery.Status.SKIPPED, str(e)
        d.save()
    except SendError as e:
        d.status, d.error = Delivery.Status.FAILED, str(e)
        d.save()
        if task is not None:
            raise task.retry(exc=e, countdown=60 * 2**d.attempts) from e


# ---------- Дайджесты ----------


def morning_text(user) -> str:
    from apps.signals.models import Signal
    from apps.tasks.jobs import is_overdue
    from apps.tasks.models import Task

    today = local_now(user).date()
    mine = Task.objects.filter(assignee=user, archived_at__isnull=True).exclude(status__in=["done", "cancelled"])
    overdue = [t for t in mine if is_overdue(t)]
    due_today = [t for t in mine if t.planned_end == today]
    p1 = [t for t in mine if t.priority == "P1" and t not in overdue and t not in due_today][:5]
    lines = [f"☀️ <b>Доброе утро, {html.escape(user.first_name or user.username)}!</b>", ""]
    if overdue:
        lines.append(f"🔴 Просрочено: {len(overdue)}")
        lines += [f"  • {html.escape(t.title)}" for t in overdue[:5]]
    lines.append(f"📌 На сегодня: {len(due_today)}")
    lines += [f"  • {html.escape(t.title)}" for t in due_today[:7]]
    if p1:
        lines.append("⭐ Приоритеты:")
        lines += [f"  • {html.escape(t.title)}" for t in p1]
    crit = [
        s
        for s in Signal.objects.filter(organization=user.organization, status="open", level="critical")
        if user.has_code(s.audience)
    ]
    if crit:
        lines.append(f"⚠️ Критичные риски: {len(crit)}")
        hide = not prefs(user)["telegram_finance_details"]
        lines += [
            f"  • {html.escape(s.title)}"
            + ("" if hide and s.audience.startswith("finance") else f": {html.escape(s.message[:150])}")
            for s in crit[:5]
        ]
    lines += ["", link("/")]
    return "\n".join(lines)


def evening_text(user) -> str:
    from apps.tasks.models import Task

    today = local_now(user).date()
    done = Task.objects.filter(assignee=user, status="done", actual_end__date=today).count()
    left = Task.objects.filter(assignee=user, planned_end__lte=today).exclude(status__in=["done", "cancelled"]).count()
    return f"🌙 <b>Итоги дня</b>\nВыполнено задач: {done}\nОсталось на сегодня и просрочено: {left}\n{link('/tasks')}"


def weekly_text(user) -> str:
    from apps.reports.services import weekly_summary

    s = weekly_summary(user, telegram=True)
    return s["text"]


@shared_task
def send_digests():
    """Запускается каждый час: отправляет дайджесты тем, у кого сейчас «их» час по часовому поясу компании."""
    from apps.identity.models import User

    sent = 0
    for u in User.objects.filter(is_active=True, deactivated_at__isnull=True).exclude(telegram_chat_id=""):
        p, now = prefs(u), local_now(u)
        plan = []
        if now.hour == int(p["morning_hour"]):
            plan.append(("digest_morning", morning_text))
            if now.weekday() == 0 and p["weekly"]:
                plan.append(("weekly", weekly_text))
        if p["evening"] and now.hour == int(p["evening_hour"]):
            plan.append(("digest_evening", evening_text))
        for kind, fn in plan:
            d, created = Delivery.objects.get_or_create(user=u, kind=kind, period=now.date().isoformat())
            if created:
                _send(None, d, fn(u))
                sent += 1
    return sent


def retry_failed(max_age_hours: int = 24) -> int:
    since = timezone.now() - timedelta(hours=max_age_hours)
    ids = list(
        Delivery.objects.filter(status="failed", created_at__gte=since, attempts__lt=6).values_list("pk", flat=True)
    )
    for i in ids:
        deliver.delay(i)
    return len(ids)
