"""Демо-данные этапа 3: счета, операции, плановые платежи, бюджеты, отгруженный заказ для P&L."""

from datetime import date, timedelta
from decimal import Decimal as D

from django.utils import timezone

from apps.finance import services as fin
from apps.finance.models import Account, Budget, Category, PlannedPayment
from apps.production import services as prod
from apps.sales import services as sales
from apps.sales.models import Customer, Order, OrderItem


def seed(org, owner, manager, master):
    if Account.objects.filter(organization=org).exists():
        return False
    today = date.today()
    fin.ensure_categories(org)
    cat = {c.name: c for c in Category.objects.filter(organization=org)}
    bank = Account.objects.create(
        organization=org, name="Расчётный счёт", opening_balance=D("1800000"), opening_date=today - timedelta(days=90)
    )
    cash = Account.objects.create(
        organization=org, name="Касса", kind="cash", opening_balance=D("40000"), opening_date=today - timedelta(days=90)
    )

    # История отгруженных заказов: выручка, себестоимость и аналитика по месяцам
    from apps.catalog.models import ProductType
    from apps.inventory import services as stock

    customers = list(Customer.objects.filter(organization=org))
    types = list(ProductType.objects.filter(organization=org).order_by("name"))
    history = [(80, 0, 34, 1), (66, 1, 28, 0), (52, 2, 40, 1), (38, 0, 30, 1), (24, 1, 26, 0), (6, 2, 36, 1)]
    for days_ago, ci, qty, ti in history:
        pt = types[ti]
        width = min(1190, pt.max_width_mm)
        thickness = 100 if 100 in pt.thicknesses_mm else pt.thicknesses_mm[0]
        for m in pt.boms.first().items.all():  # сырьё под заказ, чтобы списание прошло без минуса
            stock.create_and_post(
                org,
                material=m.material,
                kind="receipt",
                quantity=D(qty) * D(7) * m.quantity * 2,
                user=owner,
                comment="Приход под исторический заказ",
            )
        o = Order.objects.create(
            organization=org,
            number=sales.next_order_number(org),
            customer=customers[ci],
            manager=manager,
            status="agreed",
            due_date=today - timedelta(days=days_ago - 2),
            vat_mode="included",
            vat_rate=20,
        )
        OrderItem.objects.create(
            order=o,
            product_type=pt,
            length_mm=6000,
            width_mm=width,
            thickness_mm=thickness,
            quantity=qty,
            price_per_m2=pt.base_price,
            color="RAL 7024",
        )
        job = sales.submit_to_production(o, manager)
        start = today - timedelta(days=days_ago + 4)
        prod.accept(job, master, start, start + timedelta(days=2))
        prod.start(job, owner, "Демо")
        area = o.totals()["area_m2"]
        scrap = (area * D("0.01")).quantize(D("0.01"))
        prod.complete(job, master, area - scrap, scrap, "Скол при выгрузке")
        o.refresh_from_db()
        sales.ship(o, manager)
        shipped = timezone.now() - timedelta(days=days_ago)
        Order.objects.filter(pk=o.pk).update(shipped_at=shipped)
        type(job).objects.filter(pk=job.pk).update(
            actual_end=shipped - timedelta(days=1), actual_start=shipped - timedelta(days=3)
        )
        total = o.totals()["grand_total"]
        fin.post(
            org,
            owner,
            account=bank,
            date=today - timedelta(days=days_ago + 10),
            direction="in",
            amount=(total * D("0.5")).quantize(D("0.01")),
            category=cat["Оплата от покупателей"],
            counterparty=o.customer.name,
            order=o,
            comment="Аванс 50%",
        )
        fin.post(
            org,
            owner,
            account=bank,
            date=today - timedelta(days=max(days_ago - 1, 0)),
            direction="in",
            amount=total - (total * D("0.5")).quantize(D("0.01")),
            category=cat["Оплата от покупателей"],
            counterparty=o.customer.name,
            order=o,
            comment="Окончательный расчёт",
        )

    for days_ago, name, amount, who in [
        (60, "Аренда", 180000, "ИП Арендодатель"),
        (30, "Аренда", 180000, "ИП Арендодатель"),
        (55, "Зарплата производства", 420000, "Сотрудники"),
        (25, "Зарплата производства", 430000, "Сотрудники"),
        (55, "Зарплата офиса", 210000, "Сотрудники"),
        (25, "Зарплата офиса", 210000, "Сотрудники"),
        (40, "Реклама", 65000, "Яндекс Директ"),
        (12, "Реклама", 70000, "Авито"),
        (35, "Сырьё и материалы", 380000, "ООО «КомпозитСнаб»"),
        (15, "Сырьё и материалы", 240000, "ООО «ПолимерТорг»"),
        (20, "Электроэнергия цеха", 58000, "Энергосбыт"),
        (10, "Логистика", 32000, "ТК Деловые линии"),
        (8, "Налоги", 95000, "ФНС"),
        (5, "Связь и ПО", 9000, "Провайдер"),
    ]:
        fin.post(
            org,
            owner,
            account=bank,
            date=today - timedelta(days=days_ago),
            direction="out",
            amount=D(amount),
            category=cat[name],
            counterparty=who,
        )
    fin.post(
        org,
        owner,
        account=cash,
        date=today - timedelta(days=7),
        direction="out",
        amount=D(12000),
        category=cat["Прочие расходы"],
        counterparty="Хозтовары",
        comment="Расходники для цеха",
    )
    fin.transfer(org, owner, bank, cash, D(50000), today - timedelta(days=6), "Подкрепление кассы")

    o1 = Order.objects.filter(organization=org, number__endswith="0001").first()
    for days, direction, amount, name, who, confidence, order in [
        (2, "out", 180000, "Аренда", "ИП Арендодатель", "confirmed", None),
        (5, "out", 440000, "Зарплата производства", "Сотрудники", "confirmed", None),
        (5, "out", 210000, "Зарплата офиса", "Сотрудники", "confirmed", None),
        (4, "out", 225000, "Сырьё и материалы", "ООО «ПолимерТорг»", "confirmed", None),
        (12, "out", 98000, "Налоги", "ФНС", "confirmed", None),
        (3, "in", 463020, "Оплата от покупателей", "ООО «АгроСклад»", "confirmed", o1),
        (14, "in", 463020, "Оплата от покупателей", "ООО «АгроСклад»", "probable", o1),
        (-3, "in", 120000, "Оплата от покупателей", "ООО «СтройМонтаж»", "confirmed", None),
    ]:
        PlannedPayment.objects.create(
            organization=org,
            direction=direction,
            amount=D(amount),
            date=today + timedelta(days=days),
            category=cat[name],
            counterparty=who,
            confidence=confidence,
            order=order,
            created_by=owner,
        )
    month = today.replace(day=1)
    for name, amount in [
        ("Аренда", 180000),
        ("Зарплата производства", 430000),
        ("Зарплата офиса", 210000),
        ("Реклама", 60000),
        ("Логистика", 40000),
        ("Электроэнергия цеха", 55000),
    ]:
        Budget.objects.create(organization=org, month=month, category=cat[name], amount=D(amount))
    return True
