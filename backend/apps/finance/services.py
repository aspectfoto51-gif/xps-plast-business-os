"""Финансовые операции и отчёты: остатки, ДДС, P&L, план/факт, прогноз кассы, сценарии.

Все формулы прозрачны. Неизвестное значение не превращается в ноль: возвращается None и причина.
"""

import hashlib
import math
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Q, Sum

from apps.core.exceptions import BusinessRuleError
from apps.core.services import emit

from .models import DEFAULT_CATEGORIES, Account, Budget, Category, PlannedPayment, Transaction

ZERO = Decimal(0)
Q2 = Decimal("0.01")
IN, OUT = Category.Direction.INCOME, Category.Direction.EXPENSE


def q2(v):
    return None if v is None else Decimal(v).quantize(Q2, rounding=ROUND_HALF_UP)


def pct(part, base):
    """Процент отклонения; нулевая база — «не применимо» (None)."""
    if base in (None, 0) or part is None:
        return None
    return (Decimal(part) / Decimal(base) * 100).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


# ---------- Остатки и проведение ----------


def ensure_categories(organization):
    """Стандартный справочник статей создаётся один раз; дальше его правит пользователь."""
    if not Category.objects.filter(organization=organization).exists():
        Category.objects.bulk_create(
            [Category(organization=organization, name=n, direction=d, group=g) for n, d, g in DEFAULT_CATEGORIES]
        )


def account_balance(account: Account, on: date | None = None) -> Decimal:
    qs = account.transactions.all()
    if on:
        qs = qs.filter(date__lte=on)
    agg = qs.aggregate(i=Sum("amount", filter=Q(direction=IN)), o=Sum("amount", filter=Q(direction=OUT)))
    return account.opening_balance + (agg["i"] or ZERO) - (agg["o"] or ZERO)


def total_balance(organization, on: date | None = None) -> Decimal:
    return sum(
        (account_balance(a, on) for a in Account.objects.filter(organization=organization, archived_at__isnull=True)),
        ZERO,
    )


def _sync_planned(pp: PlannedPayment):
    paid = pp.transactions.aggregate(
        i=Sum("amount", filter=Q(direction=pp.direction, reversal_of__isnull=True)),
        r=Sum("amount", filter=Q(reversal_of__isnull=False)),
    )
    pp.paid_amount = (paid["i"] or ZERO) - (paid["r"] or ZERO)
    if pp.status != PlannedPayment.Status.CANCELLED:
        pp.status = (
            PlannedPayment.Status.PAID
            if pp.paid_amount >= pp.amount
            else PlannedPayment.Status.PARTIAL
            if pp.paid_amount > 0
            else PlannedPayment.Status.OPEN
        )
    pp.version += 1
    pp.save(update_fields=["paid_amount", "status", "version", "updated_at"])


def _sync_order(order):
    """Оплата заказа = поступления, привязанные к заказу, за вычетом сторно и возвратов."""
    from apps.sales.models import Order

    agg = order.transactions.aggregate(
        i=Sum("amount", filter=Q(direction=IN)), o=Sum("amount", filter=Q(direction=OUT))
    )
    paid = max((agg["i"] or ZERO) - (agg["o"] or ZERO), ZERO)
    total = order.totals()["grand_total"]
    order.paid_amount = paid
    order.payment_status = (
        Order.Payment.PAID
        if total > 0 and paid >= total
        else Order.Payment.PARTIAL
        if paid > 0
        else Order.Payment.UNPAID
    )
    order.save(update_fields=["paid_amount", "payment_status", "updated_at"])


@transaction.atomic
def post(organization, user, **data) -> Transaction:
    """Проводит операцию. Связь с плановым платежом погашает его остаток."""
    pp = data.get("planned_payment")
    if pp is not None:
        pp = PlannedPayment.objects.select_for_update().get(pk=pp.pk)
        if pp.direction != data["direction"]:
            raise BusinessRuleError("Направление операции не совпадает с плановым платежом.")
        if pp.status == PlannedPayment.Status.CANCELLED:
            raise BusinessRuleError("Плановый платёж отменён.")
        data.setdefault("category", pp.category)
        data.setdefault("order", pp.order)
        data.setdefault("purchase_order", pp.purchase_order)
    cat = data.get("category")
    if cat is not None and cat.direction != data["direction"]:
        raise BusinessRuleError(
            "Статья не подходит к направлению операции.", field_errors={"category": ["Другая статья."]}
        )
    t = Transaction.objects.create(organization=organization, created_by=user, updated_by=user, **data)
    if pp is not None:
        _sync_planned(pp)
    if t.order_id:
        _sync_order(t.order)
    emit(organization, "finance.transaction_posted", t, {"amount": str(t.amount), "direction": t.direction})
    return t


@transaction.atomic
def transfer(organization, user, src: Account, dst: Account, amount: Decimal, on: date, comment: str = ""):
    """Перевод между своими счетами: не доход и не расход компании."""
    if src.pk == dst.pk:
        raise BusinessRuleError("Счета должны различаться.")
    if amount <= 0:
        raise BusinessRuleError("Сумма должна быть больше нуля.")
    out = Transaction.objects.create(
        organization=organization,
        account=src,
        date=on,
        direction=OUT,
        amount=amount,
        comment=comment or f"Перевод на {dst.name}",
        created_by=user,
    )
    inn = Transaction.objects.create(
        organization=organization,
        account=dst,
        date=on,
        direction=IN,
        amount=amount,
        comment=comment or f"Перевод с {src.name}",
        created_by=user,
        transfer_pair=out,
    )
    out.transfer_pair = inn
    out.save(update_fields=["transfer_pair"])
    return out, inn


@transaction.atomic
def reverse(t: Transaction, user, reason: str) -> Transaction:
    """Сторно: встречная операция той же датой учёта. Исходная запись не меняется."""
    if not reason.strip():
        raise BusinessRuleError("Укажите причину сторно.", field_errors={"reason": ["Обязательно."]})
    t = Transaction.objects.select_for_update().get(pk=t.pk)
    if t.reversal_of_id or Transaction.objects.filter(reversal_of=t).exists():
        raise BusinessRuleError("Операция уже сторнирована или сама является сторно.")
    if t.transfer_pair_id:
        raise BusinessRuleError("Перевод сторнируется целиком: создайте обратный перевод.")
    rev = Transaction.objects.create(
        organization=t.organization,
        account=t.account,
        date=t.date,
        direction=OUT if t.direction == IN else IN,
        amount=t.amount,
        category=t.category,
        counterparty=t.counterparty,
        order=t.order,
        purchase_order=t.purchase_order,
        planned_payment=t.planned_payment,
        reversal_of=t,
        comment=f"Сторно: {reason}",
        created_by=user,
    )
    if t.planned_payment_id:
        _sync_planned(t.planned_payment)
    if t.order_id:
        _sync_order(t.order)
    return rev


def _company_tx(organization, start, end):
    """Операции компании за период без внутренних переводов и пар «операция + её сторно»."""
    qs = Transaction.objects.filter(organization=organization, date__range=(start, end), transfer_pair__isnull=True)
    return qs.select_related("category")


def _signed_by_category(qs):
    """Сумма по статьям с учётом сторно (сторно уменьшает исходную статью)."""
    res = defaultdict(lambda: ZERO)
    for t in qs:
        direction = t.direction
        amount = t.amount
        if t.reversal_of_id:  # сторно относится к направлению исходной операции с обратным знаком
            direction = IN if t.direction == OUT else OUT
            amount = -amount
        res[(direction, t.category_id)] += amount
    return res


# ---------- ДДС ----------


def cashflow(organization, start: date, end: date) -> dict:
    """ДДС: начальный остаток, поступления и выплаты по статьям, конечный остаток."""
    opening = total_balance(organization, start - timedelta(days=1))
    cats = {c.pk: c for c in Category.objects.filter(organization=organization)}
    sums = _signed_by_category(_company_tx(organization, start, end))
    rows = {IN: [], OUT: []}
    for (direction, cat_id), amount in sums.items():
        c = cats.get(cat_id)
        rows[direction].append(
            {
                "category_id": str(cat_id) if cat_id else None,
                "category": c.name if c else "Без статьи",
                "group": c.group if c else None,
                "amount": q2(amount),
            }
        )
    for d in rows:
        rows[d].sort(key=lambda r: -r["amount"])
    inflow = sum((r["amount"] for r in rows[IN]), ZERO)
    outflow = sum((r["amount"] for r in rows[OUT]), ZERO)
    closing = total_balance(organization, end)
    months = defaultdict(lambda: {"in": ZERO, "out": ZERO})
    for t in _company_tx(organization, start, end):
        key = t.date.replace(day=1)
        sign = -1 if t.reversal_of_id else 1
        direction = (IN if t.direction == OUT else OUT) if t.reversal_of_id else t.direction
        months[key]["in" if direction == IN else "out"] += sign * t.amount
    return {
        "start": start,
        "end": end,
        "opening": q2(opening),
        "inflow": q2(inflow),
        "outflow": q2(outflow),
        "net": q2(inflow - outflow),
        "closing": q2(closing),
        "income": rows[IN],
        "expense": rows[OUT],
        "by_month": [
            {"month": k, "in": q2(v["in"]), "out": q2(v["out"]), "net": q2(v["in"] - v["out"])}
            for k, v in sorted(months.items())
        ],
        "uncategorized": sum(1 for (_, c) in sums if c is None),
    }


# ---------- P&L ----------


def order_cost(order) -> dict:
    """Себестоимость заказа = сырьё, выданное по заданиям заказа, по учётной цене материала.

    Если у материала нет цены, себестоимость неизвестна (а не ноль).
    """
    from apps.inventory.models import StockMovement

    total, missing = ZERO, set()
    issued = StockMovement.objects.filter(production_job__order=order, status="posted").select_related("material")
    any_issue = False
    for m in issued:
        any_issue = True
        price = m.unit_cost if m.unit_cost is not None else m.material.price
        if price is None:
            missing.add(m.material.name)
            continue
        total += -m.delta * price
    if not any_issue:
        return {"materials": None, "unknown_reason": "Нет списаний сырья по заказу"}
    if missing:
        return {"materials": None, "unknown_reason": "Нет учётной цены: " + ", ".join(sorted(missing))}
    return {"materials": q2(total), "unknown_reason": None}


def order_profitability(organization, start: date, end: date) -> list[dict]:
    from apps.sales.models import Order

    rows = []
    qs = Order.objects.filter(organization=organization, shipped_at__date__range=(start, end)).select_related(
        "customer"
    )
    for o in qs.prefetch_related("items"):
        t = o.totals()
        cost = order_cost(o)
        margin = None if cost["materials"] is None else t["net_revenue"] - cost["materials"]
        rows.append(
            {
                "order_id": str(o.pk),
                "number": o.number,
                "customer": o.customer.name,
                "area_m2": t["area_m2"],
                "revenue": t["net_revenue"],
                "materials": cost["materials"],
                "unknown_reason": cost["unknown_reason"],
                "margin": q2(margin),
                "margin_pct": pct(margin, t["net_revenue"]) if t["net_revenue"] > 0 else None,
            }
        )
    return rows


def pnl(organization, start: date, end: date) -> dict:
    """Управленческий P&L. Выручка признаётся по отгрузке, без НДС; авансы выручкой не являются.

    Себестоимость реализации = сырьё по отгруженным заказам + прямые затраты (статьи группы cogs).
    Закупка сырья в P&L не попадает (иначе расход задвоится со списанием). Тело кредита, капвложения,
    НДС и выплаты собственникам — только в ДДС.
    """
    orders = order_profitability(organization, start, end)
    revenue = sum((o["revenue"] for o in orders), ZERO)
    unknown = [o for o in orders if o["materials"] is None]
    materials = None if unknown else sum((o["materials"] for o in orders), ZERO)
    cats = {c.pk: c for c in Category.objects.filter(organization=organization)}
    by_group = defaultdict(lambda: ZERO)
    by_cat = defaultdict(lambda: ZERO)
    for (_direction, cat_id), amount in _signed_by_category(_company_tx(organization, start, end)).items():
        c = cats.get(cat_id)
        if c is None:
            continue
        if c.group in (*Category.PNL_EXPENSE, Category.Group.OTHER_INCOME):
            by_group[c.group] += amount
            by_cat[c.pk] += amount
    direct = by_group[Category.Group.COGS]
    cogs = None if materials is None else materials + direct
    gross = None if cogs is None else revenue - cogs
    opex = by_group[Category.Group.OPEX]
    net = None
    if gross is not None:
        net = (
            gross
            - opex
            - by_group[Category.Group.OTHER_EXPENSE]
            - by_group[Category.Group.TAX]
            - by_group[Category.Group.INTEREST]
            + by_group[Category.Group.OTHER_INCOME]
        )
    return {
        "start": start,
        "end": end,
        "recognition": "по отгрузке, без НДС",
        "revenue": q2(revenue),
        "shipped_orders": len(orders),
        "materials": q2(materials),
        "direct_costs": q2(direct),
        "cogs": q2(cogs),
        "gross_profit": q2(gross),
        "gross_margin_pct": pct(gross, revenue) if revenue > 0 else None,
        "opex": q2(opex),
        "other_expense": q2(by_group[Category.Group.OTHER_EXPENSE]),
        "other_income": q2(by_group[Category.Group.OTHER_INCOME]),
        "tax": q2(by_group[Category.Group.TAX]),
        "interest": q2(by_group[Category.Group.INTEREST]),
        "net_profit": q2(net),
        "net_margin_pct": pct(net, revenue) if revenue > 0 else None,
        "unknown": [f"Заказ {o['number']}: {o['unknown_reason']}" for o in unknown],
        "expense_lines": [
            {"category": cats[k].name, "group": cats[k].group, "amount": q2(v)} for k, v in by_cat.items()
        ],
    }


# ---------- План/факт ----------


def plan_fact(organization, start: date, end: date) -> list[dict]:
    budgets = defaultdict(lambda: ZERO)
    for b in Budget.objects.filter(organization=organization, month__range=(start.replace(day=1), end)):
        budgets[b.category_id] += b.amount
    sums = _signed_by_category(_company_tx(organization, start, end))
    fact = defaultdict(lambda: ZERO)
    for (_, cat_id), amount in sums.items():
        fact[cat_id] += amount
    rows = []
    for c in Category.objects.filter(organization=organization, archived_at__isnull=True):
        plan, f = budgets.get(c.pk), fact.get(c.pk, ZERO)
        if plan is None and not f:
            continue
        dev = None if plan is None else f - plan
        rows.append(
            {
                "category_id": str(c.pk),
                "category": c.name,
                "direction": c.direction,
                "plan": q2(plan),
                "fact": q2(f),
                "deviation": q2(dev),
                "deviation_pct": pct(dev, plan),
            }
        )
    return rows


# ---------- Прогноз кассы и сценарии ----------


def forecast(
    organization,
    horizon: int = 30,
    scenario: str = "base",
    income_delay_days: int = 0,
    expense_growth_pct: Decimal = ZERO,
    today: date | None = None,
) -> dict:
    """B(t) = B(t−1) + ожидаемые поступления(t) − ожидаемые выплаты(t); B(0) — остаток на сегодня.

    Просроченные поступления не считаются гарантированными. Вероятные сделки — только в оптимистичном
    сценарии и отдельным слоем.
    """
    from apps.procurement.models import PurchaseOrder
    from apps.sales.models import Deal, Order

    today = today or date.today()
    end = today + timedelta(days=horizon)
    if scenario == "pessimistic":
        income_delay_days = income_delay_days or 14
        expense_growth_pct = expense_growth_pct or Decimal(10)
    inflow = defaultdict(lambda: ZERO)
    outflow = defaultdict(lambda: ZERO)
    probable = defaultdict(lambda: ZERO)
    overdue_in, items = [], []
    exp_k = 1 + Decimal(expense_growth_pct) / 100

    def add(direction, d, amount, label, kind, confirmed=True, ref=None):
        if direction == IN:
            if d < today:
                overdue_in.append({"date": d, "amount": q2(amount), "label": label, "ref": ref})
                return
            d = d + timedelta(days=income_delay_days)
            if d > end:
                return
            (inflow if confirmed else probable)[d] += amount
        else:
            d = max(d, today)  # просроченная выплата остаётся долгом на сегодня
            if d > end:
                return
            amount = amount * exp_k
            outflow[d] += amount if confirmed else ZERO
            if not confirmed:
                probable[d] -= amount
        items.append(
            {
                "date": d,
                "direction": direction,
                "amount": q2(amount),
                "label": label,
                "kind": kind,
                "confirmed": confirmed,
                "ref": ref,
            }
        )

    planned = PlannedPayment.objects.filter(
        organization=organization,
        archived_at__isnull=True,
        status__in=[PlannedPayment.Status.OPEN, PlannedPayment.Status.PARTIAL],
    )
    covered_orders, covered_pos = set(), set()
    for p in planned.select_related("category"):
        if p.order_id:
            covered_orders.add(p.order_id)
        if p.purchase_order_id:
            covered_pos.add(p.purchase_order_id)
        add(
            p.direction,
            p.date,
            p.remaining,
            p.counterparty or (p.category.name if p.category else "Плановый платёж"),
            "planned",
            p.confidence == PlannedPayment.Confidence.CONFIRMED,
            str(p.pk),
        )
    # Неоплаченные заказы без графика платежей: ожидаем остаток к обещанному сроку
    for o in (
        Order.objects.filter(
            organization=organization, status__in=[*Order.ACTIVE, Order.Status.SHIPPED], archived_at__isnull=True
        )
        .exclude(pk__in=covered_orders)
        .prefetch_related("items")
    ):
        left = o.totals()["grand_total"] - o.paid_amount
        if left > 0 and o.due_date:
            add(IN, o.due_date, left, f"Заказ {o.number}", "order", True, str(o.pk))
    for po in PurchaseOrder.objects.filter(
        organization=organization, status__in=PurchaseOrder.OPEN, payment_date__isnull=False
    ).exclude(pk__in=covered_pos):
        total = sum((i.quantity * i.price for i in po.items.all()), ZERO)
        paid = po.transactions.filter(direction=OUT).aggregate(s=Sum("amount"))["s"] or ZERO
        if total - paid > 0:
            add(OUT, po.payment_date, total - paid, f"Закупка №{po.number}", "purchase", True, str(po.pk))
    if scenario == "optimistic":
        for d in Deal.objects.filter(
            organization=organization, status__in=Deal.OPEN, amount__isnull=False, expected_confirm_date__isnull=False
        ):
            add(
                IN,
                max(d.expected_confirm_date, today),
                d.amount * d.probability / 100,
                f"Сделка «{d.title}» × {d.probability}%",
                "deal",
                False,
                str(d.pk),
            )

    b0 = total_balance(organization, today)
    buffer = Decimal(organization.rule("cash_buffer") or 0)
    bal, bal_p = b0, b0
    days, first_gap, buffer_breach = [], None, None
    min_bal, min_date = b0, today
    for i in range(horizon + 1):
        d = today + timedelta(days=i)
        bal = bal + inflow[d] - outflow[d]
        bal_p = bal_p + inflow[d] - outflow[d] + probable[d]
        days.append(
            {
                "date": d,
                "inflow": q2(inflow[d]),
                "outflow": q2(outflow[d]),
                "balance": q2(bal),
                "balance_with_probable": q2(bal_p),
            }
        )
        if bal < min_bal:
            min_bal, min_date = bal, d
        if first_gap is None and bal < 0:
            first_gap = d
        if buffer_breach is None and bal < buffer:
            buffer_breach = d
    assumptions = [
        "B(0) — сумма остатков всех счетов на сегодня по проведённым операциям.",
        "Неоплаченные заказы без графика платежей ожидаются к обещанному сроку готовности.",
        "Просроченные поступления не считаются гарантированными.",
    ]
    if income_delay_days:
        assumptions.append(f"Поступления сдвинуты на {income_delay_days} дн.")
    if expense_growth_pct:
        assumptions.append(f"Выплаты увеличены на {expense_growth_pct}%.")
    if scenario == "optimistic":
        assumptions.append("Добавлены открытые сделки × вероятность на дату ожидаемого решения.")
    return {
        "scenario": scenario,
        "horizon": horizon,
        "start_balance": q2(b0),
        "buffer": q2(buffer),
        "days": days,
        "first_gap_date": first_gap,
        "min_balance": q2(min_bal),
        "min_date": min_date,
        "max_shortage": q2(-min_bal) if min_bal < 0 else ZERO,
        "buffer_breach_date": buffer_breach,
        "overdue_incoming": overdue_in,
        "items": sorted(items, key=lambda x: x["date"]),
        "assumptions": assumptions,
    }


# ---------- «Что если» и план достижения цели ----------


def goal_plan(
    price: Decimal, variable: Decimal, fixed: Decimal, target_revenue: Decimal | None, target_profit: Decimal | None
) -> dict:
    """Пример ТЗ: цена 6 500, переменные 2 500, постоянные 150 000 → 154 м² и 466 000; для 500 000 — 163 м²."""
    contribution = price - variable
    res = {
        "contribution_per_m2": q2(contribution),
        "assumptions": [
            "Вклад на м² = цена − переменные затраты на м².",
            "Результат = м² × вклад − постоянные расходы (до налогов).",
            "Количество округляется вверх до целого м².",
        ],
    }
    if target_revenue:
        m2 = math.ceil(Decimal(target_revenue) / price) if price > 0 else None
        res["revenue_goal"] = {
            "area_m2": m2,
            "revenue": q2(m2 * price) if m2 else None,
            "result": q2(m2 * contribution - fixed) if m2 else None,
        }
    if target_profit is not None:
        if contribution <= 0:
            res["profit_goal"] = {
                "area_m2": None,
                "reason": "Цена не выше переменных затрат: цель недостижима в этой модели.",
            }
        else:
            m2 = math.ceil((Decimal(target_profit) + fixed) / contribution)
            res["profit_goal"] = {"area_m2": m2, "revenue": q2(m2 * price), "result": q2(m2 * contribution - fixed)}
    return res


def baseline(organization, days: int = 90, today: date | None = None) -> dict:
    """Фактическая база для «Что если» за последние N дней в пересчёте на 30 дней."""
    from apps.catalog.services import active_bom, item_requirement
    from apps.production.models import CapacityNorm, Resource
    from apps.sales.models import Order

    today = today or date.today()
    start = today - timedelta(days=days)
    k = Decimal(30) / Decimal(days)
    orders = list(
        Order.objects.filter(organization=organization, shipped_at__date__range=(start, today)).prefetch_related(
            "items__product_type"
        )
    )
    source = "отгрузки"
    if not orders:  # нет отгрузок — берём подтверждённые заказы как оценку
        orders = list(
            Order.objects.filter(organization=organization, status__in=Order.ACTIVE).prefetch_related(
                "items__product_type"
            )
        )
        source = "заказы в работе (отгрузок за период нет)"
        k = Decimal(1)
    area = sum((o.totals()["area_m2"] for o in orders), ZERO)
    revenue = sum((o.totals()["net_revenue"] for o in orders), ZERO)
    missing = []
    mat_cost = ZERO
    for o in orders:
        for it in o.items.all():
            bom = active_bom(it.product_type, it.thickness_mm, today)
            if bom is None:
                missing.append(f"нет спецификации для «{it.product_type.name}»")
                continue
            for bi in bom.items.select_related("material"):
                if bi.material.price is None:
                    missing.append(f"нет цены «{bi.material.name}»")
                    continue
                mat_cost += item_requirement(bi, it.area_m2, Decimal(it.quantity)) * bi.material.price
    pl = pnl(organization, start, today)
    direct = Decimal(pl["direct_costs"] or 0)
    fixed = (Decimal(pl["opex"] or 0) + Decimal(pl["other_expense"] or 0)) * Decimal(30) / Decimal(days)
    resource = Resource.objects.filter(organization=organization).first()
    rate = None
    if resource:
        rates = [n.m2_per_hour for n in CapacityNorm.objects.filter(resource=resource)]
        rate = sum(rates, ZERO) / len(rates) if rates else None
    capacity_m2 = (resource.hours_per_day * 21 * rate) if resource and rate else None
    return {
        "source": source,
        "period_days": days,
        "area_m2": q2(area * k),
        "price_per_m2": q2(revenue / area) if area else None,
        "material_per_m2": None if missing or not area else q2(mat_cost / area),
        "direct_per_m2": q2(direct / area) if area else None,
        "fixed_per_month": q2(fixed),
        "capacity_m2_per_month": q2(capacity_m2),
        "missing": sorted(set(missing)),
    }


def what_if(
    base: dict, price_pct=0, volume_pct=0, material_pct=0, fixed_pct=0, capacity_pct=0, payment_delay_days=0
) -> dict:
    """Сценарий не меняет рабочие данные: считает разницу выручки, прибыли, денег и загрузки за месяц."""

    def d(v):
        return Decimal(str(v or 0))

    def calc(price, area, mat, direct, fixed, capacity, delay):
        revenue = price * area if price is not None and area is not None else None
        var = None if mat is None or direct is None or area is None else (mat + direct) * area
        profit = None if revenue is None or var is None else revenue - var - fixed
        load = pct(area, capacity) if capacity else None
        receivables = revenue * Decimal(delay) / 30 if revenue is not None else None
        return {
            "price_per_m2": q2(price),
            "area_m2": q2(area),
            "revenue": q2(revenue),
            "variable_costs": q2(var),
            "fixed_costs": q2(fixed),
            "profit": q2(profit),
            "load_pct": load,
            "cash_tied": q2(receivables),
        }

    p0, a0 = base["price_per_m2"], base["area_m2"]
    m0, dc0 = base["material_per_m2"], base["direct_per_m2"] or ZERO
    f0, c0 = Decimal(base["fixed_per_month"] or 0), base["capacity_m2_per_month"]
    before = calc(p0, a0, m0, dc0, f0, c0, 0)
    after = calc(
        None if p0 is None else p0 * (1 + d(price_pct) / 100),
        None if a0 is None else a0 * (1 + d(volume_pct) / 100),
        None if m0 is None else m0 * (1 + d(material_pct) / 100),
        dc0,
        f0 * (1 + d(fixed_pct) / 100),
        None if c0 is None else c0 * (1 + d(capacity_pct) / 100),
        int(payment_delay_days or 0),
    )
    diff = {
        k: (None if before[k] is None or after[k] is None else q2(after[k] - before[k]))
        for k in ("revenue", "variable_costs", "fixed_costs", "profit", "cash_tied")
    }
    assumptions = [
        f"База: {base['source']} за {base['period_days']} дн., пересчёт на месяц.",
        "Изменение спроса при росте цены не предсказывается: объём меняется только параметром «объём».",
        "Сценарий не меняет цены заказов и рабочий план.",
    ]
    unknown = []
    if m0 is None:
        unknown.append("Себестоимость неизвестна: " + ("; ".join(base["missing"]) or "нет данных о продажах"))
    if p0 is None:
        unknown.append("Нет данных о продажах за период: цена и объём неизвестны.")
    if c0 is None:
        unknown.append("Мощность неизвестна: нет норматива производительности.")
    return {
        "before": before,
        "after": after,
        "diff": diff,
        "assumptions": assumptions,
        "unknown": unknown,
        "params": {
            "price_pct": price_pct,
            "volume_pct": volume_pct,
            "material_pct": material_pct,
            "fixed_pct": fixed_pct,
            "capacity_pct": capacity_pct,
            "payment_delay_days": payment_delay_days,
        },
    }


# ---------- Импорт выписки ----------


def import_hash(account_id, on, direction, amount, counterparty, comment) -> str:
    raw = (
        f"{account_id}|{on}|{direction}|{Decimal(amount):.2f}|{counterparty.strip().lower()}|{comment.strip().lower()}"
    )
    return hashlib.sha256(raw.encode()).hexdigest()


HEADERS = {
    "date": ("дата", "date", "дата операции"),
    "amount": ("сумма", "amount", "сумма операции"),
    "counterparty": ("контрагент", "плательщик/получатель", "counterparty", "получатель", "плательщик"),
    "comment": ("назначение", "назначение платежа", "комментарий", "comment", "описание"),
    "category": ("статья", "category"),
}


def _parse_rows(filename: str, content: bytes) -> list[list[str]]:
    import csv
    import io

    if filename.lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook

        ws = load_workbook(io.BytesIO(content), read_only=True, data_only=True).active
        return [["" if c is None else c for c in row] for row in ws.iter_rows(values_only=True)]
    text = content.decode("utf-8-sig", errors="replace")
    try:
        dialect = csv.Sniffer().sniff(text[:2000], delimiters=";,\t")
    except csv.Error:  # одна колонка или пустой файл
        first = text.splitlines()[0] if text.strip() else ""

        class dialect(csv.excel):
            delimiter = ";" if ";" in first else ","

    return list(csv.reader(io.StringIO(text), dialect))


def _to_date(v):
    from datetime import datetime

    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d.%m.%y", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _to_amount(v):
    try:
        s = str(v).replace("\xa0", "").replace(" ", "").replace(",", ".")
        return Decimal(s) if s else None
    except Exception:  # noqa: BLE001
        return None


def import_preview(organization, account: Account, filename: str, content: bytes) -> dict:
    """Предпросмотр импорта: ошибки и дубликаты (уже в базе и внутри файла). Ничего не сохраняет."""
    rows = [r for r in _parse_rows(filename, content) if any(str(c).strip() for c in r)]
    if not rows:
        raise BusinessRuleError("Файл пустой.")
    head = [str(c).strip().lower() for c in rows[0]]
    cols = {}
    for key, names in HEADERS.items():
        for i, h in enumerate(head):
            if h in names:
                cols[key] = i
                break
    if "date" not in cols or "amount" not in cols:
        raise BusinessRuleError("Не найдены колонки «Дата» и «Сумма» в первой строке файла.")
    cats = {c.name.lower(): c for c in Category.objects.filter(organization=organization)}
    seen, out = set(), []
    for n, r in enumerate(rows[1:], start=2):

        def cell(key, r=r):
            i = cols.get(key)
            return str(r[i]).strip() if i is not None and i < len(r) and r[i] is not None else ""

        d = _to_date(r[cols["date"]] if cols["date"] < len(r) else "")
        a = _to_amount(r[cols["amount"]] if cols["amount"] < len(r) else "")
        errors = []
        if d is None:
            errors.append("неверная дата")
        if a is None or a == 0:
            errors.append("неверная сумма")
        direction = IN if a is not None and a > 0 else OUT
        counterparty, comment = cell("counterparty"), cell("comment")
        cat = cats.get(cell("category").lower())
        h = import_hash(account.pk, d, direction, abs(a or 0), counterparty, comment) if not errors else ""
        status = "error" if errors else "ok"
        if h and (h in seen or Transaction.objects.filter(organization=organization, import_hash=h).exists()):
            status = "duplicate"
        seen.add(h)
        out.append(
            {
                "line": n,
                "date": d,
                "direction": direction,
                "amount": q2(abs(a)) if a is not None else None,
                "counterparty": counterparty,
                "comment": comment,
                "category": str(cat.pk) if cat and cat.direction == direction else None,
                "status": status,
                "errors": errors,
                "hash": h,
            }
        )
    return {
        "rows": out,
        "ok": sum(1 for r in out if r["status"] == "ok"),
        "duplicates": sum(1 for r in out if r["status"] == "duplicate"),
        "errors": sum(1 for r in out if r["status"] == "error"),
    }


@transaction.atomic
def import_confirm(organization, user, account: Account, rows: list[dict]) -> int:
    created = 0
    cats = {str(c.pk): c for c in Category.objects.filter(organization=organization)}
    for r in rows:
        on, amount = _to_date(r["date"]), _to_amount(r["amount"])
        if on is None or not amount or amount <= 0 or r.get("direction") not in (IN, OUT):
            continue
        h = import_hash(account.pk, on, r["direction"], amount, r.get("counterparty", ""), r.get("comment", ""))
        if Transaction.objects.filter(organization=organization, import_hash=h).exists():
            continue
        cat = cats.get(str(r.get("category"))) if r.get("category") else None
        if cat is not None and cat.direction != r["direction"]:
            cat = None
        post(
            organization,
            user,
            account=account,
            date=on,
            direction=r["direction"],
            amount=amount,
            category=cat,
            counterparty=r.get("counterparty", "")[:200],
            comment=r.get("comment", ""),
            import_hash=h,
        )
        created += 1
    return created
