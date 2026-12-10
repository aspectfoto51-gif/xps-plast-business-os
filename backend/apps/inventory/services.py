"""Склад: остаток = проведённые движения; доступно = остаток − активный резерв (раздел 08 ТЗ)."""

from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.catalog.models import Material
from apps.core.exceptions import BusinessRuleError

from .models import Reservation, StockMovement, Warehouse

ZERO = Decimal(0)


def default_warehouse(organization) -> Warehouse:
    wh = Warehouse.objects.filter(organization=organization, archived_at__isnull=True).order_by("created_at").first()
    return wh or Warehouse.objects.create(organization=organization, name="Основной склад")


def on_hand(material_id, warehouse_id=None) -> Decimal:
    qs = StockMovement.objects.filter(material_id=material_id, status=StockMovement.Status.POSTED)
    if warehouse_id:
        qs = qs.filter(warehouse_id=warehouse_id)
    return qs.aggregate(s=Sum("delta"))["s"] or ZERO


def reserved(material_id, exclude_job=None) -> Decimal:
    qs = Reservation.objects.filter(material_id=material_id, status=Reservation.Status.ACTIVE)
    if exclude_job is not None:
        qs = qs.exclude(production_job=exclude_job)
    return qs.aggregate(s=Sum("quantity"))["s"] or ZERO


def balance(material_id) -> dict:
    oh, rs = on_hand(material_id), reserved(material_id)
    return {"on_hand": oh, "reserved": rs, "available": oh - rs}


def _lock(material_id):
    Material.objects.select_for_update().filter(pk=material_id).first()


def signed_delta(kind: str, quantity: Decimal) -> Decimal:
    if kind in StockMovement.INCOMING:
        return abs(quantity)
    if kind in StockMovement.OUTGOING:
        return -abs(quantity)
    return quantity  # инвентаризация: знак задаёт пользователь


@transaction.atomic
def post(movement: StockMovement, user=None, allow_negative=False) -> StockMovement:
    """Атомарное проведение с блокировкой остатка материала. Повторное проведение запрещено."""
    _lock(movement.material_id)
    movement.refresh_from_db()
    if movement.status == StockMovement.Status.POSTED:
        raise BusinessRuleError("Движение уже проведено.", code="already_posted")
    if movement.delta < 0 and not allow_negative:
        current = on_hand(movement.material_id, movement.warehouse_id)
        if current + movement.delta < 0:
            raise BusinessRuleError(
                f"Недостаточно остатка: есть {current.normalize():f}, нужно {(-movement.delta).normalize():f}.",
                code="negative_stock",
            )
    movement.status = StockMovement.Status.POSTED
    movement.posted_at = timezone.now()
    movement.version += 1
    if user is not None:
        movement.updated_by = user
    movement.save(update_fields=["status", "posted_at", "version", "updated_by", "updated_at"])
    return movement


@transaction.atomic
def create_and_post(organization, *, material, kind, quantity, user=None, warehouse=None, comment="", **links):
    m = StockMovement.objects.create(
        organization=organization,
        material=material,
        warehouse=warehouse or default_warehouse(organization),
        kind=kind,
        delta=signed_delta(kind, Decimal(quantity)),
        unit_cost=links.pop("unit_cost", material.price),
        comment=comment,
        created_by=user,
        updated_by=user,
        **links,
    )
    return post(m, user)


@transaction.atomic
def reverse(movement: StockMovement, user=None, comment="") -> StockMovement:
    if movement.status != StockMovement.Status.POSTED:
        raise BusinessRuleError("Сторнировать можно только проведённое движение.")
    if hasattr(movement, "reversed_by"):
        raise BusinessRuleError("Движение уже сторнировано.", code="already_reversed")
    rev = StockMovement.objects.create(
        organization_id=movement.organization_id,
        material_id=movement.material_id,
        warehouse_id=movement.warehouse_id,
        kind=StockMovement.Kind.REVERSAL,
        delta=-movement.delta,
        unit_cost=movement.unit_cost,
        reversal_of=movement,
        comment=comment or f"Сторно движения от {movement.posted_at:%d.%m.%Y}",
        created_by=user,
        updated_by=user,
        production_job_id=movement.production_job_id,
        purchase_item_id=movement.purchase_item_id,
    )
    return post(rev, user)


@transaction.atomic
def reserve(job, material, quantity: Decimal, user=None) -> Reservation:
    _lock(material.pk)
    res, _ = Reservation.objects.update_or_create(
        production_job=job,
        material=material,
        status=Reservation.Status.ACTIVE,
        defaults={"organization_id": job.organization_id, "quantity": quantity, "created_by": user},
    )
    return res


def release(job, status=Reservation.Status.RELEASED) -> int:
    return Reservation.objects.filter(production_job=job, status=Reservation.Status.ACTIVE).update(status=status)
