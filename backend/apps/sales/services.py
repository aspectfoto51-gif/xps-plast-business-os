from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit.services import record
from apps.core.exceptions import BusinessRuleError
from apps.core.services import emit

from .models import Customer, Order, OrderVersion


def next_order_number(organization) -> str:
    from apps.identity.models import Organization

    Organization.objects.select_for_update().filter(pk=organization.pk).first()
    year = date.today().year
    prefix = f"{year % 100:02d}-"
    last = Order.objects.filter(organization=organization, number__startswith=prefix).order_by("-number").first()
    n = int(last.number.split("-")[1]) + 1 if last else 1
    return f"{prefix}{n:04d}"


def find_duplicates(organization, phone: str, email: str, exclude_id=None) -> list[Customer]:
    """Дубликаты предупреждаются, но не сливаются автоматически."""
    cond = Q()
    digits = "".join(ch for ch in phone or "" if ch.isdigit())[-10:]
    if len(digits) >= 7:
        cond |= Q(phone__contains=digits[-7:])
    if email:
        cond |= Q(email__iexact=email)
    if not cond:
        return []
    qs = Customer.objects.filter(organization=organization, archived_at__isnull=True).filter(cond)
    if exclude_id:
        qs = qs.exclude(pk=exclude_id)
    return list(qs[:5])


def snapshot(order: Order) -> dict:
    t = order.totals()
    return {
        "number": order.number,
        "customer": order.customer.name,
        "due_date": order.due_date and order.due_date.isoformat(),
        "vat_mode": order.vat_mode,
        "vat_rate": str(order.vat_rate),
        "discount": str(order.discount_amount),
        "services": str(order.services_amount),
        "totals": {k: str(v) for k, v in t.items()},
        "items": [
            {
                "product_type": i.product_type.name,
                "product_type_id": str(i.product_type_id),
                "length_mm": i.length_mm,
                "width_mm": i.width_mm,
                "thickness_mm": i.thickness_mm,
                "color": i.color,
                "quantity": i.quantity,
                "price_per_m2": str(i.price_per_m2),
                "area_m2": str(i.area_m2.quantize(Decimal("0.0001"))),
                "inserts": i.inserts,
                "inserts_count": i.inserts_count,
                "inserts_price": str(i.inserts_price),
                "cuts_count": i.cuts_count,
                "cutting_price": str(i.cutting_price),
            }
            for i in order.items.select_related("product_type")
        ],
    }


def validate_for_submit(order: Order) -> list[str]:
    problems = []
    items = list(order.items.select_related("product_type"))
    if not items:
        problems.append("В заказе нет позиций.")
    if not order.due_date:
        problems.append("Не указан обещанный срок.")
    for i in items:
        if i.dimension_problems() and not i.exception_approved_by_id:
            problems.append(
                f"Позиция {i.product_type.name} {i.length_mm}×{i.width_mm}: габариты вне справочника, "
                "нужно подтверждение руководителя."
            )
    org = order.organization
    if org.rule("require_prepayment_to_submit"):
        need = order.totals()["grand_total"] * Decimal(org.rule("prepayment_min_pct") or 0) / 100
        if order.paid_amount < need:
            problems.append(f"Нет аванса: оплачено {order.paid_amount} ₽, требуется {need:.2f} ₽.")
    return problems


@transaction.atomic
def submit_to_production(order: Order, user, request=None):
    """Фиксирует версию спецификации и создаёт ровно одно задание. Повтор дубликат не создаёт."""
    from apps.production.models import ProductionJob
    from apps.production.services import create_job_for_order

    order = Order.objects.select_for_update().get(pk=order.pk)
    existing = ProductionJob.objects.filter(order=order, batch_no=1).first()
    if existing and order.status not in Order.EDITABLE:
        return existing
    if order.status != Order.Status.AGREED:
        raise BusinessRuleError("Передать можно только согласованный заказ.", code="invalid_status")
    problems = validate_for_submit(order)
    if problems:
        raise BusinessRuleError(" ".join(problems), code="order_incomplete")
    OrderVersion.objects.get_or_create(
        order=order,
        number=order.spec_version,
        defaults={"snapshot": snapshot(order), "author": user, "reason": "Передача в производство"},
    )
    job = create_job_for_order(order, user)
    order.status = Order.Status.SUBMITTED
    order.submitted_at = timezone.now()
    order.version += 1
    order.save(update_fields=["status", "submitted_at", "version", "updated_at"])
    if request is not None:
        record(request, order, "submit_to_production")
    emit(order.organization, "order.submitted", order, {"job_id": str(job.pk)})
    return job


@transaction.atomic
def revise(order: Order, user, reason: str):
    """Изменение спецификации после передачи: новая версия, повторное согласование, факты не стираются."""
    from apps.production.models import ProductionJob

    if not reason.strip():
        raise BusinessRuleError("Укажите причину изменения.", field_errors={"reason": ["Обязательно."]})
    if order.status in (Order.Status.SHIPPED, Order.Status.CLOSED, Order.Status.CANCELLED):
        raise BusinessRuleError("Заказ уже завершён.")
    order.spec_version += 1
    order.status = Order.Status.AGREED
    order.version += 1
    order.save(update_fields=["spec_version", "status", "version", "updated_at"])
    ProductionJob.objects.filter(order=order).exclude(
        status__in=[ProductionJob.Status.DONE, ProductionJob.Status.CANCELLED]
    ).update(spec_changed=True)
    emit(order.organization, "order.revised", order, {"reason": reason})


@transaction.atomic
def ship(order: Order, user):
    if order.status != Order.Status.READY:
        raise BusinessRuleError("Отгрузить можно только готовый заказ.", code="invalid_status")
    order.status = Order.Status.SHIPPED
    order.shipped_at = timezone.now()
    order.version += 1
    order.save(update_fields=["status", "shipped_at", "version", "updated_at"])
    emit(order.organization, "order.shipped", order)


@transaction.atomic
def cancel(order: Order, user, reason: str):
    from apps.inventory.services import release
    from apps.production.models import ProductionJob

    if not reason.strip():
        raise BusinessRuleError("Укажите причину отмены.", field_errors={"reason": ["Обязательно."]})
    if order.status in (Order.Status.SHIPPED, Order.Status.CLOSED):
        raise BusinessRuleError("Отгруженный заказ отменить нельзя.")
    for job in ProductionJob.objects.filter(order=order).exclude(status=ProductionJob.Status.DONE):
        release(job)
        job.status = ProductionJob.Status.CANCELLED
        job.version += 1
        job.save(update_fields=["status", "version", "updated_at"])
    order.status = Order.Status.CANCELLED
    order.cancel_reason = reason
    order.version += 1
    order.save(update_fields=["status", "cancel_reason", "version", "updated_at"])
