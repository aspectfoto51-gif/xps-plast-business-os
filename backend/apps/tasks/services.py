from datetime import date

from django.db import transaction
from django.db.models import F, Max

from apps.core.exceptions import BusinessRuleError
from apps.notifications.services import notify

from .calendar import WorkCalendar
from .models import Task, TaskDependency


def next_number(organization) -> int:
    """Сквозной номер задачи в организации; строка организации блокируется на время транзакции."""
    from apps.identity.models import Organization

    Organization.objects.select_for_update().filter(pk=organization.pk).first()
    current = Task.objects.filter(organization=organization).aggregate(m=Max("number"))["m"]
    return (current or 0) + 1


def creates_cycle(predecessor: Task, successor: Task) -> bool:
    """Есть ли путь successor → ... → predecessor (тогда новая связь замкнёт цикл)."""
    seen, stack = set(), [successor.pk]
    while stack:
        node = stack.pop()
        if node == predecessor.pk:
            return True
        if node in seen:
            continue
        seen.add(node)
        stack.extend(TaskDependency.objects.filter(predecessor_id=node).values_list("successor_id", flat=True))
    return False


def add_dependency(predecessor: Task, successor: Task, lag_days: int = 0) -> TaskDependency:
    if predecessor.organization_id != successor.organization_id:
        raise BusinessRuleError("Задачи из разных организаций.")
    if predecessor.pk == successor.pk:
        raise BusinessRuleError("Задача не может зависеть сама от себя.", code="dependency_cycle")
    with transaction.atomic():
        if creates_cycle(predecessor, successor):
            raise BusinessRuleError("Такая связь создаёт цикл зависимостей.", code="dependency_cycle")
        dep, created = TaskDependency.objects.get_or_create(
            organization_id=predecessor.organization_id,
            predecessor=predecessor,
            successor=successor,
            defaults={"lag_days": lag_days},
        )
        if not created:
            raise BusinessRuleError("Такая связь уже есть.", code="dependency_exists")
    return dep


def _brief(t: Task) -> dict:
    return {
        "id": str(t.pk),
        "number": t.number,
        "title": t.title,
        "planned_start": t.planned_start,
        "planned_end": t.planned_end,
        "status": t.status,
    }


def preview_reschedule(task: Task, new_start: date | None, new_end: date | None) -> dict:
    """Показывает последствия переноса без записи: конфликты, ближайшую дату, связанные цель и задачи."""
    if new_start and new_end and new_start > new_end:
        raise BusinessRuleError("Начало позже окончания.", field_errors={"planned_start": ["Начало позже окончания."]})
    cal = WorkCalendar(task.organization_id)
    conflicts, earliest = [], None

    for link in task.predecessor_links.select_related("predecessor"):
        pred = link.predecessor
        if pred.planned_end is None or pred.status == Task.Status.CANCELLED:
            continue
        allowed = cal.earliest_start_after(pred.planned_end, link.lag_days)
        earliest = max(earliest, allowed) if earliest else allowed
        if new_start and new_start < allowed:
            conflicts.append(
                {
                    "kind": "predecessor",
                    "task": _brief(pred),
                    "lag_days": link.lag_days,
                    "earliest_start": allowed,
                    "message": f"Начало раньше окончания предшественника #{pred.number} (+лаг).",
                }
            )

    affected = []
    for link in task.successor_links.select_related("successor"):
        succ = link.successor
        if new_end is None or succ.status in (Task.Status.CANCELLED, Task.Status.DONE):
            continue
        required = cal.earliest_start_after(new_end, link.lag_days)
        if succ.planned_start and succ.planned_start < required:
            conflicts.append(
                {
                    "kind": "successor",
                    "task": _brief(succ),
                    "lag_days": link.lag_days,
                    "required_start": required,
                    "message": f"Зависимая задача #{succ.number} начнётся раньше, чем допускает связь.",
                }
            )
            affected.append(_brief(succ))

    return {
        "task": _brief(task),
        "current": {"planned_start": task.planned_start, "planned_end": task.planned_end},
        "proposed": {"planned_start": new_start, "planned_end": new_end},
        "earliest_start": earliest,
        "conflicts": conflicts,
        "affected_tasks": affected,
        "goal": {"id": str(task.goal_id), "title": task.goal.title} if task.goal_id else None,
        "note": "Связанные задачи не переносятся автоматически: измените их отдельно при необходимости.",
    }


def notify_assignment(task: Task, actor):
    if task.assignee_id and task.assignee_id != actor.pk:
        notify(
            task.assignee,
            kind="task_assigned",
            title=f"Вам назначена задача #{task.number}",
            body=task.title,
            dedup_key=f"task_assigned:{task.pk}:{task.version}",
            entity=task,
        )


def notify_due_change(task: Task, actor, old_end):
    users = {u for u in (task.assignee, task.initiator) if u and u.pk != actor.pk}
    for u in users:
        notify(
            u,
            kind="task_due_changed",
            title=f"Изменён срок задачи #{task.number}",
            body=f"{task.title}: {old_end or '—'} → {task.planned_end or '—'}",
            dedup_key=f"task_due:{task.pk}:{task.version}",
            entity=task,
            level="warning",
        )


def apply_status_side_effects(task: Task, old_status: str, new_status: str, now):
    """Фиксирует фактические даты при смене статуса."""
    if new_status == Task.Status.IN_PROGRESS and not task.actual_start:
        task.actual_start = now
    if new_status == Task.Status.DONE and old_status != Task.Status.DONE:
        task.actual_end = now
        if not task.actual_start:
            task.actual_start = now
    if old_status == Task.Status.DONE and new_status != Task.Status.DONE:
        task.actual_end = None  # повторное открытие; история остаётся в аудите


def bump(task: Task):
    Task.objects.filter(pk=task.pk).update(version=F("version") + 1)
