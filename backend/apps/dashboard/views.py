from datetime import timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from apps.strategy.models import Goal
from apps.strategy.serializers import GoalSerializer
from apps.tasks.jobs import is_overdue
from apps.tasks.models import Task
from apps.tasks.permissions import visible_tasks
from apps.tasks.serializers import TaskSerializer


def _tiles_not_ready(names):
    return [
        {"key": k, "title": t, "status": "no_data", "value": None, "hint": "Появится после подключения модуля " + m}
        for k, t, m in names
    ]


@api_view(["GET"])
def home(request):
    """Данные главной: плашки, мои задачи на сегодня, просрочки, прогресс целей. Всё по правам пользователя."""
    user = request.user
    org = user.organization
    now = timezone.now()
    today = now.astimezone(ZoneInfo(org.timezone)).date()
    ctx = {"request": request}

    open_tasks = (
        visible_tasks(user)
        .filter(archived_at__isnull=True)
        .exclude(status__in=[Task.Status.DONE, Task.Status.CANCELLED])
        .select_related("assignee", "initiator", "goal", "organization")
        .prefetch_related("predecessor_links")
    )

    mine = open_tasks.filter(assignee=user)
    overdue = [t for t in mine.filter(planned_end__lte=today) if is_overdue(t, now)]
    today_list = [t for t in mine.filter(planned_end=today) if t not in overdue]
    upcoming = mine.filter(planned_end__gt=today, planned_end__lte=today + timedelta(days=7)).order_by("planned_end")
    done_today = visible_tasks(user).filter(assignee=user, status=Task.Status.DONE, actual_end__date=today)

    data = {
        "date": today,
        "calculated_at": now,
        "my_tasks": {
            "overdue": TaskSerializer(overdue, many=True, context=ctx).data,
            "today": TaskSerializer(today_list, many=True, context=ctx).data,
            "upcoming": TaskSerializer(upcoming[:20], many=True, context=ctx).data,
            "done_today": done_today.count(),
        },
        "tiles": [],
        "goals": None,
        "partner_tasks": None,
    }

    if user.has_code("strategy.view"):
        goals = (
            Goal.objects.filter(organization=org, archived_at__isnull=True, parent__isnull=True)
            .exclude(status=Goal.Status.CANCELLED)
            .select_related("owner")
        )
        data["goals"] = GoalSerializer(goals, many=True, context=ctx).data
        owners = [u for u in org.users.filter(is_active=True) if u.pk != user.pk and u.is_owner]
        data["partner_tasks"] = [
            {
                "user": {"id": p.pk, "name": p.display_name},
                "open": open_tasks.filter(assignee=p).count(),
                "overdue": sum(1 for t in open_tasks.filter(assignee=p, planned_end__lte=today) if is_overdue(t, now)),
            }
            for p in owners
        ]
        data["tiles"] = _tiles_not_ready(
            [
                ("revenue", "Выручка за месяц", "«Финансы» (этап 3)"),
                ("profit", "Чистая прибыль", "«Финансы» (этап 3)"),
                ("cash", "Остаток денег", "«Финансы» (этап 3)"),
                ("cash_min", "Прогноз мин. остатка", "«Финансы» (этап 3)"),
                ("output", "Выпуск, м²", "«Производство» (этап 2)"),
                ("load", "Загрузка 14 дней", "«Производство» (этап 2)"),
            ]
        )
    return Response(data)
