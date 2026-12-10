"""Фоновые проверки задач (Celery Beat)."""

from datetime import datetime, time
from zoneinfo import ZoneInfo

from celery import shared_task
from django.utils import timezone

from apps.notifications.services import notify

from .models import Task


def due_moment(task: Task) -> datetime | None:
    """Дата без времени означает конец рабочего дня в часовом поясе компании."""
    if task.planned_end is None:
        return None
    org = task.organization
    tz = ZoneInfo(org.timezone)
    return datetime.combine(task.planned_end, time(org.workday_end_hour, 0), tzinfo=tz)


def is_overdue(task: Task, now: datetime | None = None) -> bool:
    if task.is_closed or task.planned_end is None:
        return False
    return (now or timezone.now()) > due_moment(task)


@shared_task(name="apps.tasks.jobs.check_overdue_tasks")
def check_overdue_tasks() -> int:
    now = timezone.now()
    count = 0
    qs = (
        Task.objects.select_related("organization", "assignee")
        .filter(archived_at__isnull=True, planned_end__isnull=False, planned_end__lte=now.date())
        .exclude(status__in=[Task.Status.DONE, Task.Status.CANCELLED])
    )
    for task in qs.iterator():
        if is_overdue(task, now) and task.assignee:
            n = notify(
                task.assignee,
                kind="task_overdue",
                level="warning",
                title=f"Просрочена задача #{task.number}",
                body=task.title,
                dedup_key=f"task_overdue:{task.pk}:{task.planned_end.isoformat()}",
                entity=task,
            )
            count += 1 if n else 0
    return count
