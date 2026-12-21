"""AC-03 (заказ → производство) и AC-04 (склад и закупки)."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from apps.catalog.models import BomItem, BomVersion, Material, ProductType
from apps.core.exceptions import BusinessRuleError
from apps.inventory import services as stock
from apps.procurement.models import PurchaseItem, PurchaseOrder, Supplier
from apps.procurement.services import projection, receive
from apps.production.models import CapacityNorm, ProductionJob
from apps.production.services import default_resource
from apps.sales.models import Customer, Order, OrderItem

D = Decimal


@pytest.fixture
def setup(org, make_user):
    owner = make_user("owner")
    sales = make_user("sales", role="sales")
    master = make_user("master", role="production")
    pt = ProductType.objects.create(organization=org, name="Стеновая XPS", thicknesses_mm=[50, 100])
    film = Material.objects.create(
        organization=org,
        sku="F1",
        name="Плёнка",
        unit="m2",
        min_stock=10,
        target_stock=200,
        lead_time_days=5,
        pack_size=50,
    )
    bom = BomVersion.objects.create(organization=org, product_type=pt, valid_from=date(2020, 1, 1), approved=True)
    BomItem.objects.create(bom=bom, material=film, quantity=1, waste_pct=0)
    res = default_resource(org)
    CapacityNorm.objects.create(organization=org, resource=res, product_type=pt, m2_per_hour=10)
    customer = Customer.objects.create(organization=org, name="ООО Ромашка", phone="+7 900 000-00-00")
    return locals()


def make_order(s, qty=10, length=3000, width=1000, status=Order.Status.AGREED):
    o = Order.objects.create(
        organization=s["org"],
        number=f"T-{Order.objects.count() + 1}",
        customer=s["customer"],
        status=status,
        due_date=date.today() + timedelta(days=20),
    )
    OrderItem.objects.create(
        order=o,
        product_type=s["pt"],
        length_mm=length,
        width_mm=width,
        thickness_mm=100,
        quantity=qty,
        price_per_m2=D("1500"),
    )
    return o


def test_order_area_and_vat(setup):
    o = make_order(setup)  # 3 м × 1 м × 10 = 30 м²
    o.vat_mode, o.vat_rate = Order.Vat.ON_TOP, D(20)
    t = o.totals()
    assert t["area_m2"] == D("30.0000")
    assert t["total"] == D("45000.00")
    assert t["vat"] == D("9000.00") and t["grand_total"] == D("54000.00")


def test_dimension_check_blocks_submit(setup, client_for):
    o = make_order(setup, length=9000)
    r = client_for(setup["sales"]).post(f"/api/v1/orders/{o.pk}/submit-to-production/")
    assert r.status_code == 400 and "габариты" in r.json()["message"]
    item = o.items.get()
    r = client_for(setup["owner"]).post(f"/api/v1/orders/{o.pk}/approve-exception/", {"item_id": item.pk})
    assert r.status_code == 200
    assert client_for(setup["sales"]).post(f"/api/v1/orders/{o.pk}/submit-to-production/").status_code == 200


def test_ac03_order_to_production_flow(setup, client_for):
    o = make_order(setup)
    sales, master = client_for(setup["sales"]), client_for(setup["master"])
    stock.create_and_post(setup["org"], material=setup["film"], kind="receipt", quantity=D(100))

    headers = {"HTTP_IDEMPOTENCY_KEY": "k-1"}
    r1 = sales.post(f"/api/v1/orders/{o.pk}/submit-to-production/", **headers)
    r2 = sales.post(f"/api/v1/orders/{o.pk}/submit-to-production/", **headers)
    r3 = sales.post(f"/api/v1/orders/{o.pk}/submit-to-production/")  # повтор без ключа
    assert r1.status_code == r2.status_code == r3.status_code == 200
    assert ProductionJob.objects.filter(order=o).count() == 1
    job = ProductionJob.objects.get(order=o)
    assert job.required_hours == D("3.00")  # 30 м² / 10 м²/ч
    assert job.materials.get().planned_qty == D("30")

    start = date.today() + timedelta(days=1)
    r = master.post(
        f"/api/v1/production-jobs/{job.pk}/accept/",
        {"planned_start": start.isoformat(), "planned_end": (start + timedelta(days=3)).isoformat()},
    )
    assert r.status_code == 200, r.json()
    assert stock.balance(setup["film"].pk) == {"on_hand": D(100), "reserved": D(30), "available": D(70)}
    assert master.post(f"/api/v1/production-jobs/{job.pk}/start/").status_code == 200
    r = master.post(
        f"/api/v1/production-jobs/{job.pk}/complete/",
        {"good_output_m2": "29.5", "scrap_m2": "0.5", "scrap_reason": "скол"},
        format="json",
    )
    assert r.status_code == 200, r.json()
    # продажник видит статус без ручного обновления
    assert sales.get(f"/api/v1/orders/{o.pk}/").json()["status"] == "ready"
    assert stock.balance(setup["film"].pk) == {"on_hand": D(70), "reserved": D(0), "available": D(70)}


def test_start_blocked_on_shortage(setup, client_for):
    o = make_order(setup)
    client_for(setup["sales"]).post(f"/api/v1/orders/{o.pk}/submit-to-production/")
    job = ProductionJob.objects.get(order=o)
    master = client_for(setup["master"])
    master.post(
        f"/api/v1/production-jobs/{job.pk}/accept/",
        {"planned_start": date.today().isoformat(), "planned_end": date.today().isoformat()},
    )
    r = master.post(f"/api/v1/production-jobs/{job.pk}/start/")
    assert r.status_code == 400 and r.json()["code"] == "shortage"
    r = master.post(f"/api/v1/production-jobs/{job.pk}/start/", {"override_reason": "плёнка едет"})
    assert r.status_code == 400  # мастер без права override
    r = client_for(setup["owner"]).post(f"/api/v1/production-jobs/{job.pk}/start/", {"override_reason": "плёнка едет"})
    assert r.status_code == 200


def test_return_to_sales_requires_reason(setup, client_for):
    o = make_order(setup)
    client_for(setup["sales"]).post(f"/api/v1/orders/{o.pk}/submit-to-production/")
    job = ProductionJob.objects.get(order=o)
    m = client_for(setup["master"])
    assert m.post(f"/api/v1/production-jobs/{job.pk}/return/").status_code == 400
    assert m.post(f"/api/v1/production-jobs/{job.pk}/return/", {"reason": "нет RAL"}).status_code == 200
    o.refresh_from_db()
    assert o.status == "agreed"


def test_missing_norm_gives_no_data(setup):
    setup["pt"].norms.all().delete()
    from apps.production.services import create_job_for_order, load

    o = make_order(setup)
    job = create_job_for_order(o, setup["owner"])
    assert job.required_hours is None
    job.planned_start = job.planned_end = date.today()
    job.status = "planned"
    job.save()
    days = load(setup["org"], date.today(), 1)["days"]
    assert days[0]["status"] == "no_data" and days[0]["load_pct"] is None


def test_ac04_stock_and_procurement(setup):
    org, film = setup["org"], setup["film"]
    stock.create_and_post(org, material=film, kind="receipt", quantity=D(100))
    o = make_order(setup)
    from apps.production.services import accept, create_job_for_order

    job = create_job_for_order(o, setup["owner"])
    accept(job, setup["owner"], date.today(), date.today())
    assert stock.balance(film.pk)["available"] == D(70)
    with pytest.raises(BusinessRuleError):
        stock.create_and_post(org, material=film, kind="issue", quantity=D(200))
    sup = Supplier.objects.create(organization=org, name="Плёнкоторг")
    po = PurchaseOrder.objects.create(
        organization=org, number=1, supplier=sup, status="ordered", expected_date=date.today() + timedelta(days=3)
    )
    item = PurchaseItem.objects.create(order=po, material=film, quantity=D(100), price=D(10))
    row = next(r for r in projection(org, 10) if r["sku"] == "F1")
    assert row["expected"] == D(100) and row["planned_use"] == D(30)
    receive(po, setup["owner"], {item.pk: D(40)})
    po.refresh_from_db()
    assert po.status == "partially_received"
    row = next(r for r in projection(org, 10) if r["sku"] == "F1")
    assert row["on_hand"] == D(140) and row["expected"] == D(60)
    po.status = "cancelled"
    po.save()
    row = next(r for r in projection(org, 10) if r["sku"] == "F1")
    assert row["expected"] == D(0)


def test_reversal_restores_balance(setup):
    org, film = setup["org"], setup["film"]
    mv = stock.create_and_post(org, material=film, kind="receipt", quantity=D(50))
    stock.reverse(mv)
    assert stock.balance(film.pk)["on_hand"] == D(0)
    with pytest.raises(BusinessRuleError):
        stock.reverse(mv)


def test_sales_cannot_start_job(setup, client_for):
    o = make_order(setup)
    client_for(setup["sales"]).post(f"/api/v1/orders/{o.pk}/submit-to-production/")
    job = ProductionJob.objects.get(order=o)
    assert client_for(setup["sales"]).post(f"/api/v1/production-jobs/{job.pk}/start/").status_code == 403


def test_cutting_and_inserts_go_into_order_total(setup, client_for):
    sales = client_for(setup["sales"])
    body = {
        "customer": str(setup["customer"].pk),
        "due_date": (date.today() + timedelta(days=20)).isoformat(),
        "vat_mode": "none",
        "items": [
            {
                "product_type": str(setup["pt"].pk),
                "length_mm": 3000,
                "width_mm": 1000,
                "thickness_mm": 50,
                "quantity": 4,
                "price_per_m2": "1000",
                "cuts_count": 6,
                "cutting_price": "500",
                "inserts": "закладные под крепёж",
                "inserts_count": 8,
                "inserts_price": "250.50",
            }
        ],
    }
    r = sales.post("/api/v1/orders/", body, format="json")
    assert r.status_code == 201, r.json()
    t = r.json()["totals"]
    # 12 м² × 1000 + 6 резов × 500 + 8 закладных × 250,50
    assert (D(str(t["subtotal"])), D(str(t["cutting"])), D(str(t["inserts"]))) == (D(17004), D(3000), D(2004))
    assert D(str(r.json()["items"][0]["amount"])) == D(17004)
    body["items"][0]["cutting_price"] = "-1"
    assert sales.post("/api/v1/orders/", body, format="json").status_code == 400
