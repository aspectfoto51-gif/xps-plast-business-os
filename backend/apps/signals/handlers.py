"""Обработчики событий outbox: уведомления о заказах и заданиях."""

from apps.core.tasks import handler
from apps.notifications.services import notify


def _job(event):
    from apps.production.models import ProductionJob

    return ProductionJob.objects.select_related("order__manager").filter(pk=event.entity_id).first()


def _production_users(org):
    from apps.identity.models import User

    return [
        u
        for u in User.objects.filter(organization=org, is_active=True, deactivated_at__isnull=True)
        if u.has_code("production.edit") and not u.is_owner
    ]


@handler("order.submitted")
def order_submitted(event):
    from apps.sales.models import Order

    o = Order.objects.filter(pk=event.entity_id).select_related("customer").first()
    if o is None:
        return
    for u in _production_users(o.organization):
        notify(
            u,
            kind="order.submitted",
            title=f"Новый заказ {o.number} в очереди",
            body=f"{o.customer.name}, срок {o.due_date:%d.%m.%Y}" if o.due_date else o.customer.name,
            dedup_key=f"order.submitted:{o.pk}:{o.spec_version}",
            entity=o,
        )


@handler("job.accepted")
def job_accepted(event):
    j = _job(event)
    if j and j.order.manager:
        notify(
            j.order.manager,
            kind="order.accepted",
            title=f"Заказ {j.order.number} принят в производство",
            body=f"План: {j.planned_start:%d.%m.%Y} – {j.planned_end:%d.%m.%Y}",
            dedup_key=f"job.accepted:{j.pk}:{j.version}",
            entity=j.order,
        )


@handler("job.returned")
def job_returned(event):
    j = _job(event)
    if j and j.order.manager:
        notify(
            j.order.manager,
            kind="order.returned",
            level="warning",
            title=f"Заказ {j.order.number} возвращён на уточнение",
            body=event.payload.get("reason", ""),
            dedup_key=f"job.returned:{j.pk}:{j.version}",
            entity=j.order,
        )


@handler("job.completed")
def job_completed(event):
    j = _job(event)
    if j and j.order.manager:
        notify(
            j.order.manager,
            kind="order.ready",
            title=f"Заказ {j.order.number} готов к отгрузке",
            body=f"Выпуск {j.good_output_m2} м²",
            dedup_key=f"job.completed:{j.pk}",
            entity=j.order,
        )


@handler("order.revised")
def order_revised(event):
    from apps.sales.models import Order

    o = Order.objects.filter(pk=event.entity_id).first()
    if o is None:
        return
    for u in _production_users(o.organization):
        notify(
            u,
            kind="order.changed",
            level="warning",
            title=f"Изменена спецификация заказа {o.number}",
            body=event.payload.get("reason", ""),
            dedup_key=f"order.revised:{o.pk}:{o.spec_version}",
            entity=o,
        )
