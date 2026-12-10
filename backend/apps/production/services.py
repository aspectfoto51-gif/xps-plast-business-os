"""Производственное планирование (раздел 07 ТЗ): задания, загрузка, старт и завершение."""

from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Avg, Sum
from django.utils import timezone

from apps.catalog.services import requirements_for_lines
from apps.core.exceptions import BusinessRuleError
from apps.core.services import emit
from apps.inventory import services as stock
from apps.tasks.calendar import WorkCalendar

from .models import CapacityNorm, Downtime, JobAllocation, JobMaterial, ProductionJob, Resource

Q2 = Decimal("0.01")
ZERO = Decimal(0)


def default_resource(organization) -> Resource:
    r = Resource.objects.filter(organization=organization, archived_at__isnull=True).order_by("created_at").first()
    return r or Resource.objects.create(organization=organization, name="Цех (общая мощность)")


def find_norm(resource, product_type_id, thickness):
    qs = CapacityNorm.objects.filter(resource=resource, product_type_id=product_type_id, archived_at__isnull=True)
    if thickness:
        qs = qs.filter(thickness_min_mm__lte=thickness, thickness_max_mm__gte=thickness)
    return qs.first()


def required_hours(resource, items) -> Decimal | None:
    """Часы = Σ площадь / норма м²/ч + переналадка. Нет норматива → None («недостаточно данных»)."""
    total = ZERO
    for i in items:
        norm = find_norm(resource, i.product_type_id, i.thickness_mm)
        if norm is None or norm.m2_per_hour <= 0:
            return None
        total += i.area_m2 / norm.m2_per_hour + norm.setup_hours
    return total.quantize(Q2, rounding=ROUND_HALF_UP)


def material_lines(order):
    return [
        (i.product_type, i.thickness_mm, i.area_m2, Decimal(i.quantity))
        for i in order.items.select_related("product_type")
    ]


@transaction.atomic
def create_job_for_order(order, user) -> ProductionJob:
    resource = default_resource(order.organization)
    items = list(order.items.all())
    area = sum((i.area_m2 for i in items), ZERO)
    job, created = ProductionJob.objects.get_or_create(
        order=order,
        batch_no=1,
        defaults=dict(
            organization=order.organization,
            order_version=order.spec_version,
            resource=resource,
            planned_area_m2=area,
            required_hours=required_hours(resource, items),
            created_by=user,
            updated_by=user,
        ),
    )
    if not created:  # повторная передача после изменения спецификации
        job.order_version = order.spec_version
        job.planned_area_m2 = area
        job.required_hours = required_hours(job.resource or resource, items)
        job.status = ProductionJob.Status.QUEUE if job.status != ProductionJob.Status.IN_PROGRESS else job.status
        job.version += 1
        job.save()
    reqs, _ = requirements_for_lines(material_lines(order), date.today())
    job.materials.exclude(material_id__in=reqs.keys()).delete()
    for material_id, qty in reqs.items():
        JobMaterial.objects.update_or_create(job=job, material_id=material_id, defaults={"planned_qty": qty})
    return job


def material_status(job: ProductionJob) -> list[dict]:
    """Обеспеченность сырьём: доступно для задания = остаток − резервы других заданий."""
    rows = []
    for jm in job.materials.select_related("material"):
        issued = -(job.movements.filter(material=jm.material, status="posted").aggregate(s=Sum("delta"))["s"] or ZERO)
        need = max(jm.planned_qty - issued, ZERO)
        on_hand = stock.on_hand(jm.material_id)
        available = on_hand - stock.reserved(jm.material_id, exclude_job=job)
        rows.append(
            {
                "material_id": str(jm.material_id),
                "material": jm.material.name,
                "unit": jm.material.get_unit_display(),
                "planned": jm.planned_qty,
                "issued": issued,
                "need": need,
                "on_hand": on_hand,
                "available": available,
                "shortage": max(need - available, ZERO),
            }
        )
    return rows


def has_shortage(job) -> bool:
    return any(r["shortage"] > 0 for r in material_status(job))


def allocate(job: ProductionJob):
    """Нагрузка распределяется по рабочим дням интервала равномерно."""
    job.allocations.all().delete()
    if not (job.planned_start and job.planned_end and job.required_hours):
        return
    cal = WorkCalendar(job.organization_id)
    days, d = [], job.planned_start
    while d <= job.planned_end:
        if cal.is_workday(d):
            days.append(d)
        d += timedelta(days=1)
    if not days:
        raise BusinessRuleError("В выбранном интервале нет рабочих дней.")
    per_day = (job.required_hours / len(days)).quantize(Q2)
    rest = job.required_hours - per_day * len(days)
    for idx, day in enumerate(days):
        JobAllocation.objects.create(job=job, date=day, hours=per_day + (rest if idx == len(days) - 1 else 0))


def _set_order_status(order, status):
    order.status = status
    order.version += 1
    order.save(update_fields=["status", "version", "updated_at"])


@transaction.atomic
def accept(job: ProductionJob, user, planned_start: date, planned_end: date, resource=None):
    from apps.sales.models import Order

    if job.status not in (ProductionJob.Status.QUEUE, ProductionJob.Status.ACCEPTED, ProductionJob.Status.PLANNED):
        raise BusinessRuleError("Задание уже в работе или завершено.", code="invalid_status")
    if planned_start > planned_end:
        raise BusinessRuleError("Начало позже окончания.")
    if resource is not None:
        job.resource = resource
        job.required_hours = required_hours(resource, list(job.order.items.all()))
    job.planned_start, job.planned_end = planned_start, planned_end
    job.status = ProductionJob.Status.PLANNED
    job.responsible = job.responsible or user
    job.spec_changed = False
    job.version += 1
    job.updated_by = user
    job.save()
    allocate(job)
    for jm in job.materials.all():  # резерв после согласования производством
        stock.reserve(job, jm.material, jm.planned_qty, user)
    if job.order.status in (Order.Status.SUBMITTED,):
        _set_order_status(job.order, Order.Status.ACCEPTED)
    emit(job.organization, "job.accepted", job)
    return job


@transaction.atomic
def return_to_sales(job: ProductionJob, user, reason: str):
    from apps.sales.models import Order

    if not reason.strip():
        raise BusinessRuleError("Укажите причину возврата.", field_errors={"reason": ["Обязательно."]})
    if job.status not in (ProductionJob.Status.QUEUE, ProductionJob.Status.ACCEPTED, ProductionJob.Status.PLANNED):
        raise BusinessRuleError("Задание уже в работе.")
    stock.release(job)
    job.allocations.all().delete()
    job.status = ProductionJob.Status.RETURNED
    job.return_reason = reason
    job.version += 1
    job.save()
    _set_order_status(job.order, Order.Status.AGREED)
    emit(job.organization, "job.returned", job, {"reason": reason})


@transaction.atomic
def start(job: ProductionJob, user, override_reason: str = ""):
    from apps.sales.models import Order

    if job.status not in (ProductionJob.Status.PLANNED, ProductionJob.Status.ACCEPTED, ProductionJob.Status.PAUSED):
        raise BusinessRuleError("Задание нельзя начать в текущем статусе.", code="invalid_status")
    if job.organization.rule("block_start_on_shortage") and has_shortage(job):
        if not override_reason.strip():
            raise BusinessRuleError("Не хватает сырья. Старт возможен только с указанием причины.", code="shortage")
        if not user.has_code("production.override") and not user.is_owner:
            raise BusinessRuleError("Старт без сырья разрешён только руководителю.", code="shortage")
        job.override_reason = override_reason
    job.status = ProductionJob.Status.IN_PROGRESS
    job.actual_start = job.actual_start or timezone.now()
    job.started_by = user
    job.version += 1
    job.save()
    if job.order.status in (Order.Status.SUBMITTED, Order.Status.ACCEPTED):
        _set_order_status(job.order, Order.Status.IN_PRODUCTION)
    return job


@transaction.atomic
def complete(
    job: ProductionJob,
    user,
    good_m2: Decimal,
    scrap_m2: Decimal = ZERO,
    scrap_reason: str = "",
    consumption: dict | None = None,
):
    """Фиксирует выпуск, списывает сырьё по факту (или по расчёту) и снимает резерв."""
    from apps.sales.models import Order

    if job.status != ProductionJob.Status.IN_PROGRESS:
        raise BusinessRuleError("Завершить можно только задание в работе.", code="invalid_status")
    if good_m2 < 0 or scrap_m2 < 0:
        raise BusinessRuleError("Выпуск и брак не могут быть отрицательными.")
    if scrap_m2 > 0 and not scrap_reason.strip():
        raise BusinessRuleError("Укажите причину брака.", field_errors={"scrap_reason": ["Обязательно."]})
    consumption = {str(k): Decimal(str(v)) for k, v in (consumption or {}).items()}
    for row in material_status(job):
        qty = consumption.get(row["material_id"], row["need"])
        jm = job.materials.get(material_id=row["material_id"])
        jm.actual_qty = (jm.actual_qty or ZERO) + qty
        jm.save(update_fields=["actual_qty"])
        if qty > 0:
            stock.create_and_post(
                job.organization,
                material=jm.material,
                kind="issue",
                quantity=qty,
                user=user,
                production_job=job,
                comment=f"Выдача по заказу {job.order.number}",
            )
    stock.release(job, status="consumed")
    job.good_output_m2, job.scrap_m2, job.scrap_reason = good_m2, scrap_m2, scrap_reason
    job.status = ProductionJob.Status.DONE
    job.actual_end = timezone.now()
    job.version += 1
    job.save()
    if not job.order.jobs.exclude(status__in=[ProductionJob.Status.DONE, ProductionJob.Status.CANCELLED]).exists():
        _set_order_status(job.order, Order.Status.READY)
    emit(job.organization, "job.completed", job)
    return job


def load(organization, start_date: date, days: int = 14, resource=None) -> dict:
    """Плановая загрузка дня = Σ требуемых часов заданий / доступные часы × 100%."""
    from apps.sales.models import Deal

    resource = resource or default_resource(organization)
    cal = WorkCalendar(organization.pk)
    end = start_date + timedelta(days=days - 1)
    planned = defaultdict(Decimal)
    for a in JobAllocation.objects.filter(
        job__resource=resource, date__range=(start_date, end), job__status__in=ProductionJob.ACTIVE
    ):
        planned[a.date] += a.hours
    no_norm_jobs = ProductionJob.objects.filter(
        resource=resource,
        status__in=ProductionJob.ACTIVE,
        required_hours__isnull=True,
        planned_start__lte=end,
        planned_end__gte=start_date,
    )
    missing_days = set()
    for j in no_norm_jobs:
        d = max(j.planned_start, start_date)
        while d <= min(j.planned_end, end):
            missing_days.add(d)
            d += timedelta(days=1)
    downtime = defaultdict(Decimal)
    for dt in Downtime.objects.filter(resource=resource, date__range=(start_date, end), archived_at__isnull=True):
        downtime[dt.date] += dt.hours
    avg_rate = CapacityNorm.objects.filter(resource=resource).aggregate(a=Avg("m2_per_hour"))["a"]
    potential = defaultdict(Decimal)
    per_day = resource.hours_per_day or Decimal(8)
    for deal in Deal.objects.filter(
        organization=organization,
        status__in=Deal.OPEN,
        expected_production_date__range=(start_date, end),
        area_m2__isnull=False,
    ):
        if not avg_rate:
            continue
        # потенциальные часы раскладываются по рабочим дням начиная с ожидаемой даты, не больше дневной мощности
        left = deal.area_m2 * deal.probability / 100 / Decimal(avg_rate)
        d = deal.expected_production_date
        while left > 0 and d <= end:
            if cal.is_workday(d):
                chunk = min(left, per_day)
                potential[d] += chunk
                left -= chunk
            d += timedelta(days=1)

    rows = []
    for i in range(days):
        d = start_date + timedelta(days=i)
        available = max(resource.hours_per_day - downtime[d], ZERO) if cal.is_workday(d) else ZERO
        status = "ok"
        pct = None
        if d in missing_days:
            status = "no_data"
        elif available > 0:
            pct = (planned[d] / available * 100).quantize(Decimal("0.1"))
            if pct > organization.rule("load_warning_pct"):
                status = "overload"
        elif planned[d] > 0:
            status = "overload"
        rows.append(
            {
                "date": d,
                "workday": cal.is_workday(d),
                "available_hours": available,
                "planned_hours": planned[d],
                "potential_hours": potential[d].quantize(Q2),
                "load_pct": pct,
                "status": status,
            }
        )
    total_av = sum((r["available_hours"] for r in rows), ZERO)
    total_pl = sum((r["planned_hours"] for r in rows), ZERO)
    return {
        "resource": {"id": str(resource.pk), "name": resource.name},
        "days": rows,
        "total_load_pct": (total_pl / total_av * 100).quantize(Decimal("0.1")) if total_av else None,
        "has_missing_norms": bool(missing_days),
    }
