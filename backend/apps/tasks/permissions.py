from django.db.models import Q

from .models import Task


def visible_tasks(user, qs=None):
    """Политика видимости (раздел 03 ТЗ), применяется на сервере к спискам, поиску и карточкам."""
    qs = qs if qs is not None else Task.objects.all()
    qs = qs.filter(organization=user.organization)
    personal_or_mine = Q(initiator=user) | Q(assignee=user) | Q(watchers=user)
    rules = Q(type__in=[Task.Type.DEPARTMENT, Task.Type.CROSS]) | (Q(type=Task.Type.PERSONAL) & personal_or_mine)
    if user.has_code("strategy.view"):
        rules |= Q(type=Task.Type.STRATEGIC)
    return qs.filter(rules).distinct()


def can_edit(user, task: Task) -> bool:
    if user.has_code("tasks.edit_all"):
        return True
    if user.pk in (task.assignee_id, task.initiator_id):
        return True
    dept = task.department
    return bool(dept and dept.head_id == user.pk)
