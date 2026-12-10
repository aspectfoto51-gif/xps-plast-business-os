"""Еженедельная сводка собственникам и аналитика (раздел 11 ТЗ). Разделы — строго по правам получателя."""

import html
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Count, Q

ZERO = Decimal(0)


def _money(v):
    if v is None:
        return "нет данных"
    return f"{Decimal(v):,.0f} ₽".replace(",", " ")


def _num(v, unit=""):
    if v is None:
        return "нет данных"
    return f"{Decimal(v):,.1f}".replace(",", " ").replace(".0", "") + (f" {unit}" if unit else "")


def weekly_summary(user, end: date | None = None, telegram: bool = False) -> dict:
    from apps.notifications.delivery import prefs
    from apps.production.models import ProductionJob
    from apps.production.services import load
    from apps.sales.models import Deal, Order
    from apps.signals.models import Signal
    from apps.strategy.models import Goal
    from apps.tasks.jobs import is_overdue
    from apps.tasks.models import Task

    org = user.organization
    end = end or date.today()
    start = end - timedelta(days=6)
    sections = []

    if user.has_code("strategy.view"):
        tasks = Task.objects.filter(organization=org, archived_at__isnull=True)
        done = tasks.filter(status="done", actual_end__date__range=(start, end)).count()
        active = [t for t in tasks.exclude(status__in=["done", "cancelled"])]
        overdue = sum(1 for t in active if is_overdue(t))
        goals = Goal.objects.filter(organization=org, archived_at__isnull=True, level="year").exclude(
            status__in=["done", "cancelled"]
        )
        sections.append(
            {
                "key": "strategy",
                "title": "Стратегия и задачи",
                "items": [
                    ("Выполнено задач за неделю", done),
                    ("Просрочено сейчас", overdue),
                    ("Доля просроченных", f"{overdue * 100 // len(active)}%" if active else "нет задач"),
                    ("Годовых целей в работе", goals.count()),
                ],
            }
        )

    if user.has_code("sales.view"):
        deals = Deal.objects.filter(organization=org, created_at__date__range=(start, end))
        won = Deal.objects.filter(organization=org, status="won", closed_at__date__range=(start, end)).count()
        orders = Order.objects.filter(organization=org, created_at__date__range=(start, end)).exclude(
            status="cancelled"
        )
        shipped = Order.objects.filter(organization=org, shipped_at__date__range=(start, end)).prefetch_related("items")
        revenue = sum((o.totals()["net_revenue"] for o in shipped), ZERO)
        show = user.has_code("finance.view") or user.has_code("sales.edit")
        sections.append(
            {
                "key": "sales",
                "title": "Продажи",
                "items": [
                    ("Новых сделок", deals.count()),
                    ("Выиграно сделок", won),
                    ("Новых заказов", orders.count()),
                    ("Отгружено заказов", shipped.count()),
                    ("Выручка по отгрузке, без НДС", _money(revenue) if show else "скрыто"),
                ],
            }
        )

    if user.has_code("production.view"):
        done = ProductionJob.objects.filter(organization=org, status="done", actual_end__date__range=(start, end))
        out = sum((j.good_output_m2 or ZERO for j in done), ZERO)
        scrap = sum((j.scrap_m2 or ZERO for j in done), ZERO)
        ld = load(org, end + timedelta(days=1), 14)
        sections.append(
            {
                "key": "production",
                "title": "Производство",
                "items": [
                    ("Выпуск", _num(out, "м²")),
                    ("Брак", _num(scrap, "м²") + (f" ({scrap / (out + scrap) * 100:.1f}%)" if out + scrap > 0 else "")),
                    ("Заданий завершено", done.count()),
                    (
                        "Загрузка следующих 14 дней",
                        f"{ld['total_load_pct']}%" if ld["total_load_pct"] is not None else "нет данных",
                    ),
                ],
            }
        )

    if user.has_code("finance.balances"):
        from apps.finance.services import forecast, pnl, total_balance

        p = pnl(org, start, end)
        f = forecast(org, 30)
        sections.append(
            {
                "key": "finance",
                "title": "Финансы",
                "items": [
                    ("Деньги на счетах", _money(total_balance(org))),
                    ("Выручка за неделю", _money(p["revenue"])),
                    ("Валовая прибыль", _money(p["gross_profit"])),
                    ("Чистая управленческая прибыль", _money(p["net_profit"])),
                    ("Минимум остатка в ближайшие 30 дней", f"{_money(f['min_balance'])} ({f['min_date']:%d.%m})"),
                    ("Кассовый разрыв", f"{f['first_gap_date']:%d.%m.%Y}" if f["first_gap_date"] else "не ожидается"),
                ],
            }
        )

    sig = [s for s in Signal.objects.filter(organization=org, status="open") if user.has_code(s.audience)]
    sections.append(
        {
            "key": "signals",
            "title": "Активные риски",
            "items": [
                ("Критичных", sum(1 for s in sig if s.level == "critical")),
                ("Требуют внимания", sum(1 for s in sig if s.level == "warning")),
            ],
            "list": [{"title": s.title, "level": s.level, "message": s.message, "link": s.link} for s in sig[:10]],
        }
    )

    hide_fin = telegram and not prefs(user)["telegram_finance_details"]
    lines = [f"📊 <b>Сводка за неделю {start:%d.%m}–{end:%d.%m}</b>"]
    for s in sections:
        if hide_fin and s["key"] == "finance":
            lines += ["", "<b>Финансы</b>: подробности в приложении"]
            continue
        lines += ["", f"<b>{html.escape(s['title'])}</b>"] + [
            f"• {html.escape(str(k))}: {html.escape(str(v))}" for k, v in s["items"]
        ]
    return {
        "start": start,
        "end": end,
        "sections": [{**s, "items": [{"label": k, "value": v} for k, v in s["items"]]} for s in sections],
        "text": "\n".join(lines),
    }


def _months(start: date, end: date):
    d = start.replace(day=1)
    while d <= end:
        yield d
        d = (d + timedelta(days=32)).replace(day=1)


def _month_end(m: date) -> date:
    return (m + timedelta(days=32)).replace(day=1) - timedelta(days=1)


def analytics(user, section: str, start: date, end: date) -> dict:
    """Ряды по месяцам. Месяц без данных — None (на графике разрыв), а не ноль."""
    from apps.sales.models import Deal, Order

    org = user.organization
    months = list(_months(start, end))
    if section == "sales":
        rows = []
        for m in months:
            me = min(_month_end(m), end)
            deals = Deal.objects.filter(organization=org, created_at__date__range=(m, me))
            closed = Deal.objects.filter(organization=org, closed_at__date__range=(m, me))
            won, lost = closed.filter(status="won").count(), closed.filter(status="lost").count()
            shipped = list(
                Order.objects.filter(organization=org, shipped_at__date__range=(m, me)).prefetch_related("items")
            )
            rev = sum((o.totals()["net_revenue"] for o in shipped), ZERO) if shipped else None
            area = sum((o.totals()["area_m2"] for o in shipped), ZERO) if shipped else None
            rows.append(
                {
                    "month": m,
                    "leads": deals.count(),
                    "won": won,
                    "lost": lost,
                    "conversion_pct": round(won / (won + lost) * 100, 1) if won + lost else None,
                    "revenue": rev,
                    "area_m2": area,
                    "avg_check": (rev / len(shipped)).quantize(Decimal("1")) if shipped else None,
                }
            )
        by_manager = list(
            Order.objects.filter(organization=org, created_at__date__range=(start, end))
            .exclude(status="cancelled")
            .values("manager__first_name", "manager__last_name")
            .annotate(n=Count("id"))
            .order_by("-n")
        )
        by_source = list(
            Deal.objects.filter(organization=org, created_at__date__range=(start, end))
            .values("customer__source")
            .annotate(n=Count("id"), won=Count("id", filter=Q(status="won")))
            .order_by("-n")
        )
        if not (user.has_code("finance.view") or user.has_code("sales.edit")):
            for r in rows:
                r["revenue"] = r["avg_check"] = None
        return {
            "months": rows,
            "by_manager": [
                {"manager": f"{r['manager__first_name']} {r['manager__last_name']}".strip() or "—", "orders": r["n"]}
                for r in by_manager
            ],
            "by_source": [
                {"source": r["customer__source"] or "не указан", "deals": r["n"], "won": r["won"]} for r in by_source
            ],
        }
    if section == "production":
        from apps.production.models import ProductionJob

        rows = []
        for m in months:
            me = min(_month_end(m), end)
            planned = ProductionJob.objects.filter(organization=org, planned_end__range=(m, me)).exclude(
                status__in=["cancelled", "returned"]
            )
            done = list(
                ProductionJob.objects.filter(
                    organization=org, status="done", actual_end__date__range=(m, me)
                ).select_related("order")
            )
            plan_area = sum((j.planned_area_m2 for j in planned), ZERO) if planned.exists() else None
            fact = sum((j.good_output_m2 or ZERO for j in done), ZERO) if done else None
            scrap = sum((j.scrap_m2 or ZERO for j in done), ZERO) if done else None
            on_time = sum(1 for j in done if j.order.due_date and j.actual_end.date() <= j.order.due_date)
            rows.append(
                {
                    "month": m,
                    "plan_m2": plan_area,
                    "fact_m2": fact,
                    "scrap_m2": scrap,
                    "scrap_pct": round(scrap / (fact + scrap) * 100, 1) if done and fact + scrap > 0 else None,
                    "on_time_pct": round(on_time / len(done) * 100, 1) if done else None,
                    "jobs_done": len(done),
                }
            )
        return {"months": rows}
    if section == "procurement":
        from apps.inventory.models import StockMovement
        from apps.procurement.models import PurchaseOrder

        rows = []
        for m in months:
            me = min(_month_end(m), end)
            pos = PurchaseOrder.objects.filter(
                organization=org, expected_date__range=(m, me), status__in=["partially_received", "received", "closed"]
            )
            on_time, lead = 0, []
            for po in pos:
                first = (
                    StockMovement.objects.filter(purchase_item__order=po, kind="receipt").order_by("posted_at").first()
                )
                if first and first.posted_at:
                    if first.posted_at.date() <= po.expected_date:
                        on_time += 1
                    if po.order_date:
                        lead.append((first.posted_at.date() - po.order_date).days)
            n = pos.count()
            rows.append(
                {
                    "month": m,
                    "deliveries": n,
                    "on_time_pct": round(on_time / n * 100, 1) if n else None,
                    "avg_lead_days": round(sum(lead) / len(lead), 1) if lead else None,
                }
            )
        return {"months": rows}
    if section == "finance":
        from apps.finance.services import cashflow, pnl

        if not user.has_code("finance.view"):
            return {"months": []}
        rows = []
        for m in months:
            me = min(_month_end(m), end)
            cf, p = cashflow(org, m, me), pnl(org, m, me)
            show = user.has_code("finance.balances")
            rows.append(
                {
                    "month": m,
                    "inflow": cf["inflow"],
                    "outflow": cf["outflow"],
                    "revenue": p["revenue"],
                    "gross_profit": p["gross_profit"],
                    "net_profit": p["net_profit"] if show else None,
                    "closing": cf["closing"] if show else None,
                }
            )
        return {"months": rows}
    if section == "strategy":
        from apps.tasks.models import Task

        rows = []
        for m in months:
            me = min(_month_end(m), end)
            due = Task.objects.filter(organization=org, planned_end__range=(m, me)).exclude(status="cancelled")
            n = due.count()
            late = sum(
                1
                for t in due
                if (t.status != "done" and me < date.today())
                or (t.actual_end and t.planned_end and t.actual_end.date() > t.planned_end)
            )
            rows.append(
                {
                    "month": m,
                    "tasks_due": n,
                    "late_pct": round(late / n * 100, 1) if n else None,
                    "done": due.filter(status="done").count(),
                }
            )
        return {"months": rows}
    return {"months": []}


def to_csv(rows: list[dict]) -> str:
    import csv
    import io

    if not rows:
        return ""
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()), delimiter=";")
    w.writeheader()
    for r in rows:
        w.writerow({k: ("" if v is None else v) for k, v in r.items()})
    return "﻿" + buf.getvalue()
