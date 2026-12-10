"""Правила сигналов (раздел 10 ТЗ). Каждый сигнал содержит формулу, значения, дату расчёта, ссылку и действие.

Уникальный ключ «правило + сущность» не даёт одинаковому активному риску плодить дубликаты на каждом запуске.
"""

import logging
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.notifications.services import notify

from .models import Signal

logger = logging.getLogger(__name__)
LEVEL_ORDER = {"info": 0, "warning": 1, "critical": 2}


def rub(v) -> str:
    """Деньги для текста сигнала: 30 000 ₽, отрицательные со знаком «-»."""
    v = Decimal(v or 0)
    s = f"{abs(v):,.0f}".replace(",", " ")
    return f"-{s} ₽" if v < 0 else f"{s} ₽"


def num(v) -> str:
    return f"{Decimal(v or 0):,.0f}".replace(",", " ")


def ddmm(d) -> str:
    return d.strftime("%d.%m.%Y") if d else "—"


@dataclass
class Found:
    key: str
    level: str
    title: str
    message: str
    audience: str
    formula: str = ""
    values: dict = field(default_factory=dict)
    link: str = ""
    responsible: object = None


def rule_cash_gap(org, today):
    from apps.finance.models import Account
    from apps.finance.services import forecast

    if not Account.objects.filter(organization=org).exists():
        return [
            Found(
                "data:finance_accounts",
                "info",
                "Недостаточно данных: нет денежных счетов",
                "Прогноз кассового разрыва не считается: заведите счета и начальные остатки в разделе «Финансы».",
                "finance.view",
                link="/finance",
            )
        ]
    f = forecast(org, 30, today=today)
    vals = {
        "start_balance": str(f["start_balance"]),
        "min_balance": str(f["min_balance"]),
        "min_date": str(f["min_date"]),
        "buffer": str(f["buffer"]),
    }
    formula = "B(t) = B(t−1) + поступления(t) − выплаты(t), B(0) — остаток на сегодня; горизонт 30 дней"
    if f["first_gap_date"]:
        return [
            Found(
                "cash_gap",
                "critical",
                "Риск кассового разрыва",
                f"Прогноз остатка {rub(f['min_balance'])} на {ddmm(f['min_date'])}, первый минус "
                f"{ddmm(f['first_gap_date'])}. Не хватает {rub(f['max_shortage'])}.",
                "finance.balances",
                formula,
                vals,
                "/finance?tab=forecast",
            )
        ]
    if f["buffer_breach_date"]:
        return [
            Found(
                "cash_gap",
                "warning",
                "Остаток ниже денежного буфера",
                f"{ddmm(f['buffer_breach_date'])} остаток опустится ниже буфера {rub(f['buffer'])}; минимум "
                f"{rub(f['min_balance'])} на {ddmm(f['min_date'])}.",
                "finance.balances",
                formula,
                vals,
                "/finance?tab=forecast",
            )
        ]
    return []


def rule_overdue_income(org, today):
    from apps.finance.models import PlannedPayment

    out = []
    for p in PlannedPayment.objects.filter(
        organization=org, direction="in", status__in=["open", "partial"], date__lt=today
    ):
        out.append(
            Found(
                f"overdue_in:{p.pk}",
                "warning",
                f"Просрочено поступление: {p.counterparty or 'платёж'}",
                f"Ожидалось {rub(p.remaining)} {ddmm(p.date)}. В прогнозе не считается гарантированным. "
                "Введите новую дату или отмените.",
                "finance.view",
                "плановая дата < сегодня, остаток > 0",
                {"remaining": str(p.remaining), "date": str(p.date)},
                "/finance?tab=calendar",
            )
        )
    return out


def rule_capacity(org, today):
    from apps.production.services import load

    data = load(org, today, 14)
    out = []
    over = [d for d in data["days"] if d["status"] == "overload"]
    if over:
        worst = max(over, key=lambda d: d["load_pct"] or 0)
        out.append(
            Found(
                "capacity_overload",
                "warning",
                "Перегрузка цеха",
                f"Дней с загрузкой выше {org.rule('load_warning_pct')}%: {len(over)}. Максимум "
                f"{worst['load_pct'] or '—'}% на {ddmm(worst['date'])}.",
                "production.view",
                "загрузка дня = Σ требуемых часов / доступные часы × 100%",
                {"days": [str(d["date"]) for d in over]},
                "/production",
            )
        )
    if data["has_missing_norms"]:
        out.append(
            Found(
                "data:norms",
                "info",
                "Недостаточно данных: нет нормативов",
                "По части заданий нет норматива производительности, загрузка этих дней не рассчитана.",
                "production.view",
                link="/production",
            )
        )
    return out


def rule_stock(org, today):
    from apps.procurement.services import projection

    out = []
    for r in projection(org, 30, today=today):
        if r["shortage_date"] and r["order_by"] and r["order_by"] <= today + timedelta(days=2):
            level = "critical" if r["shortage_date"] <= today + timedelta(days=3) else "warning"
            out.append(
                Found(
                    f"stock:{r['material_id']}",
                    level,
                    f"Запас ниже минимума: {r['name']}",
                    f"Прогноз опустится ниже минимума {ddmm(r['shortage_date'])}. Рекомендуем заказать "
                    f"{num(r['recommended_qty'])} {r['unit']} до {ddmm(r['order_by'])}.",
                    "procurement.view",
                    "остаток + подтверждённые приходы − плановый расход < минимальный запас",
                    {
                        "available": str(r["available"]),
                        "min_stock": str(r["min_stock"]),
                        "recommended": str(r["recommended_qty"]),
                    },
                    "/procurement",
                )
            )
    return out


def rule_po_overdue(org, today):
    from apps.procurement.models import PurchaseOrder

    return [
        Found(
            f"po_overdue:{po.pk}",
            "warning",
            f"Просрочена поставка №{po.number}",
            f"{po.supplier.name}: ожидалась {ddmm(po.expected_date)}. В прогнозе запаса не учитывается.",
            "procurement.view",
            "ожидаемая дата < сегодня, статус открыт",
            {"expected_date": str(po.expected_date)},
            "/procurement",
        )
        for po in PurchaseOrder.objects.filter(
            organization=org, status__in=PurchaseOrder.OPEN, expected_date__lt=today
        ).select_related("supplier")
    ]


def rule_late_jobs(org, today):
    from apps.production.models import ProductionJob

    out = []
    for j in ProductionJob.objects.filter(organization=org, status__in=ProductionJob.ACTIVE).select_related("order"):
        due = j.order.due_date
        if due and ((j.planned_end and j.planned_end > due) or today > due):
            out.append(
                Found(
                    f"late_job:{j.pk}",
                    "warning",
                    f"Заказ {j.order.number} не успевает к сроку",
                    f"Обещано клиенту {ddmm(due)}, план окончания {ddmm(j.planned_end)}.",
                    "production.view",
                    "план окончания > обещанный срок",
                    {"due": str(due), "planned_end": str(j.planned_end)},
                    "/production",
                    j.order.manager,
                )
            )
    return out


def rule_kpi(org, today):
    from apps.strategy.models import Goal
    from apps.strategy.progress import kpi_progress

    out = []
    lag = Decimal(org.rule("kpi_lag_warning_pct") or 10)
    for g in Goal.objects.filter(
        organization=org,
        archived_at__isnull=True,
        status__in=["planned", "in_progress"],
        target_value__isnull=False,
        start_date__isnull=False,
        target_date__isnull=False,
    ):
        fact = g.kpi_values.filter(kind="fact", archived_at__isnull=True).order_by("-period_end").first()
        if fact is None:
            continue
        p = kpi_progress(g.base_value, g.target_value, fact.value, g.direction)
        total = (g.target_date - g.start_date).days
        if p.percent is None or total <= 0:
            continue
        time_pct = Decimal(min(max((today - g.start_date).days, 0), total)) / total * 100
        if time_pct - p.percent > lag:
            out.append(
                Found(
                    f"kpi:{g.pk}",
                    "warning",
                    f"KPI ниже плана: {g.title}",
                    f"Выполнено {p.percent}% при прошедшем времени {time_pct:.0f}% (порог {lag}%).",
                    "strategy.view",
                    f"{p.formula}; отставание = доля времени − прогресс",
                    {"progress": str(p.percent), "time_pct": f"{time_pct:.1f}"},
                    "/strategy",
                    g.owner,
                )
            )
    return out


def rule_dependencies(org, today):
    from apps.tasks.calendar import WorkCalendar
    from apps.tasks.models import TaskDependency

    cal = WorkCalendar(org.pk)
    out = []
    for dep in TaskDependency.objects.filter(organization=org).select_related("predecessor", "successor"):
        a, b = dep.predecessor, dep.successor
        if b.status in ("done", "cancelled") or not a.planned_end or not b.planned_start:
            continue
        earliest = cal.earliest_start_after(a.planned_end, dep.lag_days)
        if b.planned_start < earliest:
            out.append(
                Found(
                    f"dep:{dep.pk}",
                    "warning",
                    f"Срок нарушает зависимость: {b.title}",
                    f"«{b.title}» начинается {ddmm(b.planned_start)}, но после «{a.title}» "
                    f"(до {ddmm(a.planned_end)}) можно не раньше {ddmm(earliest)}.",
                    "tasks.view_all",
                    "начало ≥ окончание предшественника + 1 раб. день + лаг",
                    {},
                    "/gantt",
                    b.assignee,
                )
            )
    return out


def rule_growth_without_profit(org, today):
    """Клиентов больше, прибыль не растёт: сравнение равных периодов по 30 дней."""
    from apps.finance.services import pnl
    from apps.sales.models import Order

    cur_s, prev_s = today - timedelta(days=29), today - timedelta(days=59)
    cur = pnl(org, cur_s, today)
    prev = pnl(org, prev_s, cur_s - timedelta(days=1))

    def cust(s, e):
        qs = Order.objects.filter(organization=org, shipped_at__date__range=(s, e))
        return qs.values("customer").distinct().count()

    c1, c0 = cust(cur_s, today), cust(prev_s, cur_s - timedelta(days=1))
    if min(cur["shipped_orders"], prev["shipped_orders"]) < 3:  # минимальная выборка
        return []
    if cur["gross_profit"] is None or prev["gross_profit"] is None:
        return [
            Found(
                "data:costs",
                "info",
                "Недостаточно данных: себестоимость",
                "Нельзя сравнить прибыль периодов: " + "; ".join((cur["unknown"] + prev["unknown"])[:3]),
                "finance.view",
                link="/finance?tab=pnl",
            )
        ]
    if c1 > c0 and cur["gross_profit"] <= prev["gross_profit"]:
        avg = lambda p: (p["revenue"] / p["shipped_orders"]) if p["shipped_orders"] else 0  # noqa: E731
        return [
            Found(
                "growth_no_profit",
                "info",
                "Клиентов больше, а прибыль не растёт",
                f"Клиентов {c0} → {c1}; валовая прибыль {rub(prev['gross_profit'])} → {rub(cur['gross_profit'])}; "
                f"средний чек {rub(avg(prev))} → {rub(avg(cur))}; маржа {prev['gross_margin_pct']}% → "
                f"{cur['gross_margin_pct']}%; операционные расходы {rub(prev['opex'])} → {rub(cur['opex'])}. "
                "Проверьте цены и затраты.",
                "finance.view",
                "сравнение последних 30 дней с предыдущими 30; маржа = валовая прибыль / выручка",
                {"customers": [c0, c1]},
                "/finance?tab=pnl",
            )
        ]
    return []


RULES = [
    rule_cash_gap,
    rule_overdue_income,
    rule_capacity,
    rule_stock,
    rule_po_overdue,
    rule_late_jobs,
    rule_kpi,
    rule_dependencies,
    rule_growth_without_profit,
]


def recipients(org, s: Signal):
    from apps.identity.models import User

    users = [
        u
        for u in User.objects.filter(organization=org, is_active=True, deactivated_at__isnull=True)
        if u.has_code(s.audience)
    ]
    if s.responsible and s.responsible not in users and s.responsible.is_active:
        users.append(s.responsible)
    return users


def _notify(org, s: Signal):
    for u in recipients(org, s):
        notify(
            u,
            kind=f"signal.{s.rule}",
            title=s.title,
            body=s.message,
            level=s.level,
            dedup_key=f"signal:{s.pk}:{s.level}:{s.occurrences}",
            entity=s,
        )


@transaction.atomic
def run_rules(org, today: date | None = None) -> dict:
    today = today or timezone.localdate()
    now = timezone.now()
    found = {}
    for rule in RULES:
        try:
            with transaction.atomic():  # точка сохранения: ошибка правила не ломает транзакцию
                for f in rule(org, today):
                    found[f.key] = (rule.__name__.removeprefix("rule_"), f)
        except Exception:  # noqa: BLE001 — одно сломанное правило не должно останавливать остальные
            logger.exception("Правило %s упало", rule.__name__)
    opened = 0
    for key, (rule, f) in found.items():
        s = Signal.objects.select_for_update().filter(organization=org, key=key).first()
        notify_needed = False
        if s is None:
            s = Signal(organization=org, key=key, rule=rule, occurrences=1)
            notify_needed = True
        elif s.status == Signal.Status.RESOLVED:
            s.status, s.occurrences, s.resolved_at = Signal.Status.OPEN, s.occurrences + 1, None
            notify_needed = True
        elif s.status == Signal.Status.OPEN and LEVEL_ORDER[f.level] > LEVEL_ORDER[s.level]:
            notify_needed = True  # эскалация
        elif s.status == Signal.Status.DISMISSED and LEVEL_ORDER[f.level] > LEVEL_ORDER[s.level]:
            s.status, s.occurrences = Signal.Status.OPEN, s.occurrences + 1
            notify_needed = True
        s.level, s.title, s.message, s.formula = f.level, f.title, f.message, f.formula
        s.values, s.link, s.audience, s.responsible = f.values, f.link, f.audience, f.responsible
        s.last_seen, s.calculated_on = now, today
        s.save()
        if notify_needed and s.status == Signal.Status.OPEN:
            _notify(org, s)
            opened += 1
    resolved = (
        Signal.objects.filter(organization=org, status=Signal.Status.OPEN)
        .exclude(key__in=found.keys())
        .update(status=Signal.Status.RESOLVED, resolved_at=now, resolution="Условие устранено")
    )
    return {"active": len(found), "notified": opened, "resolved": resolved}
