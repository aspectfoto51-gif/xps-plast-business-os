"""Потребность и закупка (раздел 08 ТЗ)."""

import math
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Max

from apps.catalog.models import Material
from apps.core.exceptions import BusinessRuleError
from apps.inventory import services as stock
from apps.production.models import ProductionJob

from .models import PurchaseItem, PurchaseOrder

ZERO = Decimal(0)


def next_po_number(organization) -> int:
    from apps.identity.models import Organization

    Organization.objects.select_for_update().filter(pk=organization.pk).first()
    return (PurchaseOrder.objects.filter(organization=organization).aggregate(m=Max("number"))["m"] or 0) + 1


@transaction.atomic
def receive(po: PurchaseOrder, user, lines: dict) -> PurchaseOrder:
    """lines = {item_id: qty}. Частичный приход уменьшает ожидаемый остаток поставки."""
    po = PurchaseOrder.objects.select_for_update().get(pk=po.pk)
    if po.status not in PurchaseOrder.OPEN:
        raise BusinessRuleError(
            "Приход возможен только по согласованному или заказанному заказу.", code="invalid_status"
        )
    items = {str(i.pk): i for i in po.items.select_related("material")}
    for item_id, qty in lines.items():
        qty = Decimal(str(qty))
        if qty <= 0:
            continue
        item = items.get(str(item_id))
        if item is None:
            raise BusinessRuleError("Позиция не найдена.")
        stock.create_and_post(
            po.organization,
            material=item.material,
            kind="receipt",
            quantity=qty,
            user=user,
            purchase_item=item,
            unit_cost=item.price,
            comment=f"Приход по закупке №{po.number}",
        )
        item.received_quantity += qty
        item.save(update_fields=["received_quantity"])
    all_items = list(po.items.all())
    po.status = (
        PurchaseOrder.Status.RECEIVED
        if all(i.received_quantity >= i.quantity for i in all_items)
        else PurchaseOrder.Status.PARTIAL
        if any(i.received_quantity > 0 for i in all_items)
        else po.status
    )
    po.version += 1
    po.save(update_fields=["status", "version", "updated_at"])
    return po


def _round_pack(qty: Decimal, pack: Decimal) -> Decimal:
    if pack <= 0:
        return qty
    return Decimal(math.ceil(qty / pack)) * pack


def projection(organization, horizon_days: int = 60, today: date | None = None) -> list[dict]:
    """Прогнозный запас по дням: остаток + подтверждённые приходы − плановый расход.

    Плановый расход берётся по незавершённым заданиям; резерв этих же заданий отдельно не вычитается,
    поэтому учитывается один раз.
    """
    today = today or date.today()
    end = today + timedelta(days=horizon_days)
    consumption = defaultdict(lambda: defaultdict(Decimal))
    jobs = ProductionJob.objects.filter(organization=organization, status__in=[*ProductionJob.ACTIVE, "queue"])
    for job in jobs.prefetch_related("materials"):
        day = max(job.planned_start or today, today)
        for jm in job.materials.all():
            issued = -sum((m.delta for m in job.movements.filter(material_id=jm.material_id, status="posted")), ZERO)
            consumption[jm.material_id][day] += max(jm.planned_qty - issued, ZERO)
    receipts = defaultdict(lambda: defaultdict(Decimal))
    overdue = defaultdict(list)
    for item in PurchaseItem.objects.filter(
        order__organization=organization, order__status__in=PurchaseOrder.OPEN
    ).select_related("order"):
        if item.remaining <= 0:
            continue
        exp = item.order.expected_date or end
        if exp < today:
            overdue[item.material_id].append({"po": item.order.number, "expected_date": exp, "qty": item.remaining})
            continue  # просроченный приход не считается гарантированным
        receipts[item.material_id][exp] += item.remaining

    result = []
    for m in Material.objects.filter(organization=organization, archived_at__isnull=True).order_by("name"):
        bal = stock.balance(m.pk)
        level = bal["on_hand"]
        need_date, min_level, min_date = None, level, today
        points = []
        for i in range(horizon_days + 1):
            d = today + timedelta(days=i)
            level += receipts[m.pk][d] - consumption[m.pk][d]
            points.append(level)
            if level < min_level:
                min_level, min_date = level, d
            if need_date is None and level < m.min_stock:
                need_date = d
        rec_qty, order_by = ZERO, None
        if need_date is not None:
            arrival = max(need_date, today + timedelta(days=m.lead_time_days))
            level_at_arrival = points[(arrival - today).days] if arrival <= end else points[-1]
            rec_qty = _round_pack(max(ZERO, m.target_stock - level_at_arrival), m.pack_size)
            order_by = need_date - timedelta(days=m.lead_time_days + m.safety_days)
        result.append(
            {
                "material_id": str(m.pk),
                "sku": m.sku,
                "name": m.name,
                "unit": m.get_unit_display(),
                **bal,
                "min_stock": m.min_stock,
                "target_stock": m.target_stock,
                "expected": sum(receipts[m.pk].values(), ZERO),
                "planned_use": sum(consumption[m.pk].values(), ZERO),
                "projected_min": min_level,
                "projected_min_date": min_date,
                "shortage_date": need_date,
                "recommended_qty": rec_qty,
                "order_by": order_by,
                "order_overdue": bool(order_by and order_by < today),
                "overdue_receipts": overdue[m.pk],
            }
        )
    return result
