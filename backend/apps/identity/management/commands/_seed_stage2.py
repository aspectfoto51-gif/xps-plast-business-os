"""Демо-данные этапа 2: справочники, нормативы, склад, поставщики, сделки и заказы."""

from datetime import date, timedelta
from decimal import Decimal as D

from apps.catalog.models import BomItem, BomVersion, Material, ProductType
from apps.inventory import services as stock
from apps.procurement.models import PurchaseItem, PurchaseOrder, Supplier
from apps.production import services as prod
from apps.production.models import CapacityNorm
from apps.sales import services as sales
from apps.sales.models import Customer, Deal, Order, OrderItem


def seed(org, owner, manager, master):
    if ProductType.objects.filter(organization=org).exists():
        return False
    today = date.today()
    wall = ProductType.objects.create(
        organization=org,
        name="Стеновая панель XPS",
        technology="XPS + FRP",
        thicknesses_mm=[50, 80, 100, 150],
        base_price=D("2150"),
    )
    roof = ProductType.objects.create(
        organization=org,
        name="Кровельная панель XPS",
        technology="XPS + FRP, усиленная",
        thicknesses_mm=[100, 150, 200],
        base_price=D("2600"),
        max_width_mm=1000,
    )
    s1 = Supplier.objects.create(
        organization=org, name="ООО «КомпозитСнаб»", phone="+7 495 100-00-01", lead_time_days=10, terms="Предоплата 50%"
    )
    s2 = Supplier.objects.create(organization=org, name="ООО «ПолимерТорг»", phone="+7 495 100-00-02", lead_time_days=5)
    mats = {}
    for sku, name, kind, unit, price, mn, tgt, sup, lt, pack in [
        ("FRP-12", "Лист FRP 1,2 мм", "frp", "m2", "290", 500, 2500, s1, 10, 100),
        ("XPS-100", "Плита XPS 100 мм", "xps", "m2", "300", 300, 1500, s2, 5, 50),
        ("GL-PU", "Клей полиуретановый", "glue", "kg", "350", 100, 600, s2, 5, 20),
        ("FL-01", "Плёнка защитная", "packaging", "m2", "12", 500, 3000, s2, 5, 500),
    ]:
        mats[sku] = Material.objects.create(
            organization=org,
            sku=sku,
            name=name,
            kind=kind,
            unit=unit,
            price=D(price),
            min_stock=mn,
            target_stock=tgt,
            supplier=sup,
            lead_time_days=lt,
            pack_size=pack,
        )
    for pt in (wall, roof):
        bom = BomVersion.objects.create(
            organization=org, product_type=pt, valid_from=today - timedelta(days=365), approved=True
        )
        BomItem.objects.create(bom=bom, material=mats["FRP-12"], quantity=1, surfaces=2, waste_pct=3)
        BomItem.objects.create(bom=bom, material=mats["XPS-100"], quantity=1, waste_pct=2)
        BomItem.objects.create(bom=bom, material=mats["GL-PU"], quantity=D("0.35"), waste_pct=5)
        BomItem.objects.create(bom=bom, material=mats["FL-01"], quantity=1, surfaces=2)
    res = prod.default_resource(org)
    res.name, res.shifts_per_day = "Линия сборки панелей", 1
    res.save()
    CapacityNorm.objects.create(organization=org, resource=res, product_type=wall, m2_per_hour=40, setup_hours=D("0.5"))
    CapacityNorm.objects.create(organization=org, resource=res, product_type=roof, m2_per_hour=30, setup_hours=D("0.5"))
    for sku, qty in [("FRP-12", 3200), ("XPS-100", 1300), ("GL-PU", 420), ("FL-01", 2800)]:
        stock.create_and_post(
            org, material=mats[sku], kind="receipt", quantity=D(qty), user=owner, comment="Начальный остаток"
        )
    po = PurchaseOrder.objects.create(
        organization=org,
        number=1,
        supplier=s2,
        status="ordered",
        order_date=today,
        expected_date=today + timedelta(days=4),
        created_by=owner,
    )
    PurchaseItem.objects.create(order=po, material=mats["XPS-100"], quantity=600, price=D("295"))

    customers = [
        Customer.objects.create(
            organization=org, name="ООО «АгроСклад»", phone="+7 900 111-22-33", source="Сайт", manager=manager
        ),
        Customer.objects.create(
            organization=org,
            name="ИП Смирнов А. В.",
            kind="person",
            phone="+7 900 222-33-44",
            source="Рекомендация",
            manager=manager,
        ),
        Customer.objects.create(
            organization=org, name="ООО «СтройМонтаж»", phone="+7 900 333-44-55", source="Авито", manager=manager
        ),
    ]
    Deal.objects.create(
        organization=org,
        customer=customers[2],
        title="Ангар 24×48, стены",
        product_type=wall,
        area_m2=1400,
        amount=D("3010000"),
        probability=60,
        status="proposal",
        manager=manager,
        expected_confirm_date=today + timedelta(days=5),
        expected_production_date=today + timedelta(days=9),
        next_step="Перезвонить по КП",
    )
    Deal.objects.create(
        organization=org,
        customer=customers[1],
        title="Гараж",
        product_type=wall,
        area_m2=180,
        amount=D("387000"),
        probability=30,
        status="negotiation",
        manager=manager,
        expected_production_date=today + timedelta(days=12),
        next_step="Замер",
    )

    def order(cust, rows, due_days, status="agreed"):
        o = Order.objects.create(
            organization=org,
            number=sales.next_order_number(org),
            customer=cust,
            manager=manager,
            status=status,
            due_date=today + timedelta(days=due_days),
            vat_mode="included",
            vat_rate=20,
            created_by=manager,
        )
        for pt, length, width, th, qty in rows:
            OrderItem.objects.create(
                order=o,
                product_type=pt,
                length_mm=length,
                width_mm=width,
                thickness_mm=th,
                quantity=qty,
                price_per_m2=pt.base_price,
                color="RAL 9003",
            )
        return o

    o1 = order(customers[0], [(wall, 6000, 1190, 100, 40), (roof, 6000, 1000, 150, 20)], 10)
    o2 = order(customers[1], [(wall, 3000, 1190, 100, 24)], 14)
    order(customers[0], [(wall, 4500, 1190, 80, 12)], 21, status="draft")
    j1 = sales.submit_to_production(o1, manager)
    sales.submit_to_production(o2, manager)
    start = today if today.weekday() < 5 else today + timedelta(days=7 - today.weekday())
    prod.accept(j1, master, start, start + timedelta(days=3))
    prod.start(j1, owner, "Демо: старт при частичном наличии")
    return True
