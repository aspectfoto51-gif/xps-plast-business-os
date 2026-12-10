from datetime import timedelta
from decimal import Decimal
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


def _fmt(v, unit=""):
    if v is None:
        return None
    s = f"{Decimal(v):,.0f}".replace(",", " ")
    return f"{s} {unit}".strip()


def _tile(key, title, value, link, hint="", level="ok", missing=""):
    """Плашка: значение или явное «нет данных» с причиной — неизвестное не показывается нулём."""
    if value is None:
        return {
            "key": key,
            "title": title,
            "status": "no_data",
            "value": None,
            "hint": missing or "нет данных",
            "level": "info",
            "link": link,
        }
    return {"key": key, "title": title, "status": "ok", "value": value, "hint": hint, "level": level, "link": link}


def build_tiles(user, today):
    from apps.signals.models import Signal

    org = user.organization
    tiles = []
    month = today.replace(day=1)
    if user.has_code("finance.view"):
        from apps.finance.models import Account
        from apps.finance.services import forecast, pnl, total_balance

        p = pnl(org, month, today)
        tiles.append(
            _tile(
                "revenue",
                "Выручка за месяц",
                _fmt(p["revenue"], "₽"),
                "/finance?tab=pnl",
                f"отгружено заказов: {p['shipped_orders']}, без НДС",
            )
        )
        if user.has_code("finance.balances"):
            tiles.append(
                _tile(
                    "profit",
                    "Чистая прибыль за месяц",
                    _fmt(p["net_profit"], "₽"),
                    "/finance?tab=pnl",
                    "управленческая",
                    "ok" if (p["net_profit"] or 0) >= 0 else "warning",
                    (p["unknown"] or ["нет данных"])[0],
                )
            )
            has_acc = Account.objects.filter(organization=org).exists()
            tiles.append(
                _tile(
                    "cash",
                    "Деньги на счетах",
                    _fmt(total_balance(org), "₽") if has_acc else None,
                    "/finance",
                    "все счета",
                    missing="нет денежных счетов",
                )
            )
            if has_acc:
                f = forecast(org, 30)
                level = "critical" if f["first_gap_date"] else "warning" if f["buffer_breach_date"] else "ok"
                tiles.append(
                    _tile(
                        "cash_min",
                        "Мин. остаток за 30 дней",
                        _fmt(f["min_balance"], "₽"),
                        "/finance?tab=forecast",
                        f"на {f['min_date']:%d.%m}",
                        level,
                    )
                )
    if user.has_code("production.view"):
        from apps.production.models import ProductionJob
        from apps.production.services import load

        done = ProductionJob.objects.filter(organization=org, status="done", actual_end__date__gte=month)
        out = sum((j.good_output_m2 or 0 for j in done), Decimal(0))
        ld = load(org, today, 14)
        pct = ld["total_load_pct"]
        tiles.append(_tile("output", "Выпуск за месяц", _fmt(out, "м²"), "/production", f"заданий: {done.count()}"))
        tiles.append(
            _tile(
                "load",
                "Загрузка 14 дней",
                f"{pct}%" if pct is not None else None,
                "/production",
                "часть нормативов не заполнена" if ld["has_missing_norms"] else "",
                "warning" if pct is not None and pct > org.rule("load_warning_pct") else "ok",
                "нет мощности или нормативов",
            )
        )
    if user.has_code("sales.view") and not user.has_code("finance.view"):
        from apps.sales.models import Order

        active = Order.objects.filter(organization=org, status__in=Order.ACTIVE).prefetch_related("items")
        tiles.append(
            _tile(
                "orders",
                "Заказы в работе",
                str(active.count()),
                "/sales",
                _fmt(sum((o.totals()["area_m2"] for o in active), Decimal(0)), "м²"),
            )
        )
    sig = [x for x in Signal.objects.filter(organization=org, status="open") if user.has_code(x.audience)]
    crit = sum(1 for x in sig if x.level == "critical")
    tiles.append(
        _tile(
            "risks",
            "Активные риски",
            str(len(sig)),
            "/notifications?tab=risks",
            f"критичных: {crit}" if crit else "",
            "critical" if crit else "warning" if sig else "ok",
        )
    )
    return tiles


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
    data["tiles"] = build_tiles(user, today)
    return Response(data)
