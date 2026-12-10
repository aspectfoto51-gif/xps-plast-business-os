"""AC-05 (кассовый разрыв), AC-06 («Что если»), формулы раздела 09–10."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from apps.core.exceptions import BusinessRuleError
from apps.finance import services
from apps.finance.models import Account, Budget, Category, PlannedPayment, Transaction

D = Decimal
TODAY = date.today()


@pytest.fixture
def fin(org, make_user):
    owner = make_user("owner")
    services.ensure_categories(org)
    acc = Account.objects.create(
        organization=org, name="Банк", opening_balance=D(100_000), opening_date=TODAY - timedelta(days=10)
    )
    cat = {c.name: c for c in Category.objects.filter(organization=org)}
    return {"org": org, "owner": owner, "acc": acc, "cat": cat}


def test_ac05_cash_gap_and_no_double_count(fin, client_for):
    org, acc, cat = fin["org"], fin["acc"], fin["cat"]
    pay_day = TODAY + timedelta(days=5)
    pp = PlannedPayment.objects.create(
        organization=org,
        direction="out",
        amount=D(130_000),
        date=pay_day,
        category=cat["Сырьё и материалы"],
        counterparty="Поставщик",
    )
    f = services.forecast(org, 7)
    assert f["start_balance"] == D("100000.00")
    day5 = next(d for d in f["days"] if d["date"] == pay_day)
    assert day5["balance"] == D("-30000.00")
    assert f["first_gap_date"] == pay_day and f["max_shortage"] == D("30000.00")

    # сигнал до даты платежа
    from apps.signals.engine import run_rules
    from apps.signals.models import Signal

    run_rules(org, today=TODAY)
    s = Signal.objects.get(organization=org, rule="cash_gap", status="open")
    assert "-30" in s.message.replace(" ", "").replace(" ", "")
    run_rules(org, today=TODAY)  # повторный расчёт не создаёт дубликат
    assert Signal.objects.filter(organization=org, rule="cash_gap").count() == 1

    # фактическая оплата погашает план: расход не задваивается
    r = client_for(fin["owner"]).post(
        "/api/v1/transactions/",
        {
            "account": str(acc.pk),
            "date": TODAY.isoformat(),
            "direction": "out",
            "amount": "130000",
            "planned_payment": str(pp.pk),
        },
        format="json",
    )
    assert r.status_code == 201, r.json()
    pp.refresh_from_db()
    assert pp.status == "paid" and pp.remaining == 0
    f = services.forecast(org, 7)
    assert f["start_balance"] == D("-30000.00")
    assert f["days"][-1]["balance"] == D("-30000.00")


def test_partial_payment_reduces_obligation(fin):
    org, acc = fin["org"], fin["acc"]
    pp = PlannedPayment.objects.create(
        organization=org, direction="out", amount=D(50_000), date=TODAY + timedelta(days=3)
    )
    services.post(org, fin["owner"], account=acc, date=TODAY, direction="out", amount=D(20_000), planned_payment=pp)
    pp.refresh_from_db()
    assert pp.status == "partial" and pp.remaining == D(30_000)
    t = Transaction.objects.get(planned_payment=pp)
    services.reverse(t, fin["owner"], "ошибка")
    pp.refresh_from_db()
    assert pp.status == "open" and pp.remaining == D(50_000)
    with pytest.raises(BusinessRuleError):
        services.reverse(t, fin["owner"], "ещё раз")


def test_overdue_income_not_guaranteed(fin):
    org = fin["org"]
    PlannedPayment.objects.create(organization=org, direction="in", amount=D(70_000), date=TODAY - timedelta(days=2))
    f = services.forecast(org, 7)
    assert f["days"][-1]["balance"] == D("100000.00")
    assert f["overdue_incoming"][0]["amount"] == D("70000.00")


def test_transfer_is_not_income_or_expense(fin):
    org, acc = fin["org"], fin["acc"]
    cash = Account.objects.create(organization=org, name="Касса", kind="cash", opening_date=TODAY - timedelta(days=10))
    services.transfer(org, fin["owner"], acc, cash, D(10_000), TODAY)
    cf = services.cashflow(org, TODAY.replace(day=1), TODAY)
    assert cf["inflow"] == 0 and cf["outflow"] == 0
    assert services.total_balance(org) == D(100_000)
    assert services.account_balance(cash) == D(10_000)


def test_pnl_excludes_inventory_capex_loan_body(fin):
    org, acc, cat = fin["org"], fin["acc"], fin["cat"]
    for name, amount in [
        ("Сырьё и материалы", 40_000),
        ("Оборудование", 30_000),
        ("Погашение тела кредита", 20_000),
        ("Аренда", 15_000),
        ("Проценты по кредитам", 1_000),
    ]:
        services.post(org, fin["owner"], account=acc, date=TODAY, direction="out", amount=D(amount), category=cat[name])
    services.post(
        org,
        fin["owner"],
        account=acc,
        date=TODAY,
        direction="in",
        amount=D(50_000),
        category=cat["Оплата от покупателей"],
    )  # аванс — не выручка
    p = services.pnl(org, TODAY.replace(day=1), TODAY)
    assert p["revenue"] == 0 and p["opex"] == D(15_000) and p["interest"] == D(1_000)
    cf = services.cashflow(org, TODAY.replace(day=1), TODAY)
    assert cf["outflow"] == D(106_000) and cf["inflow"] == D(50_000)
    assert cf["closing"] == D(44_000)


def test_plan_fact_zero_base(fin):
    org, cat = fin["org"], fin["cat"]
    Budget.objects.create(organization=org, month=TODAY.replace(day=1), category=cat["Реклама"], amount=D(0))
    Budget.objects.create(organization=org, month=TODAY.replace(day=1), category=cat["Аренда"], amount=D(10_000))
    services.post(
        org, fin["owner"], account=fin["acc"], date=TODAY, direction="out", amount=D(12_000), category=cat["Аренда"]
    )
    services.post(
        org, fin["owner"], account=fin["acc"], date=TODAY, direction="out", amount=D(5_000), category=cat["Реклама"]
    )
    rows = {r["category"]: r for r in services.plan_fact(org, TODAY.replace(day=1), TODAY)}
    assert rows["Аренда"]["deviation"] == D(2_000) and rows["Аренда"]["deviation_pct"] == D("20.0")
    assert rows["Реклама"]["deviation_pct"] is None  # нулевая база — «не применимо»


def test_goal_plan_example_from_spec():
    r = services.goal_plan(D(6500), D(2500), D(150_000), D(1_000_000), D(500_000))
    assert r["revenue_goal"]["area_m2"] == 154 and r["revenue_goal"]["result"] == D(466_000)
    assert r["profit_goal"]["area_m2"] == 163 and r["profit_goal"]["revenue"] == D(1_059_500)
    r = services.goal_plan(D(2000), D(2500), D(150_000), None, D(500_000))
    assert r["profit_goal"]["area_m2"] is None


def test_ac06_what_if_price_does_not_change_orders(fin, client_for):
    base = {
        "source": "test",
        "period_days": 30,
        "area_m2": D(1000),
        "price_per_m2": D(2000),
        "material_per_m2": D(900),
        "direct_per_m2": D(100),
        "fixed_per_month": D(300_000),
        "capacity_m2_per_month": D(2000),
        "missing": [],
    }
    r = services.what_if(base, price_pct=10)
    assert r["before"]["profit"] == D(700_000) and r["after"]["profit"] == D(900_000)
    assert r["diff"]["profit"] == D(200_000) and r["after"]["area_m2"] == D(1000)
    unknown = services.what_if({**base, "material_per_m2": None, "missing": ["нет цены «Клей»"]}, price_pct=10)
    assert unknown["after"]["profit"] is None and "Клей" in unknown["unknown"][0]
    # через API: заказы не меняются
    from apps.sales.models import Order

    before = list(Order.objects.values_list("version", flat=True))
    assert (
        client_for(fin["owner"]).post("/api/v1/finance/what-if/", {"price_pct": 10}, format="json").status_code == 200
    )
    assert list(Order.objects.values_list("version", flat=True)) == before


def test_import_preview_and_dedup(fin, client_for):
    from django.core.files.uploadedfile import SimpleUploadedFile

    csv = (
        "Дата;Сумма;Контрагент;Назначение;Статья\n01.12.2026;-15000;ООО Аренда;Аренда декабрь;Аренда\n"
        "01.12.2026;-15000;ООО Аренда;Аренда декабрь;Аренда\nxx;100;;;\n"
    )
    c = client_for(fin["owner"])
    r = c.post(
        "/api/v1/transactions/import-preview/",
        {"account": str(fin["acc"].pk), "file": SimpleUploadedFile("v.csv", csv.encode())},
        format="multipart",
    )
    assert r.status_code == 200, r.json()
    d = r.json()
    assert (d["ok"], d["duplicates"], d["errors"]) == (1, 1, 1)
    rows = [x for x in d["rows"] if x["status"] == "ok"]
    assert (
        c.post(
            "/api/v1/transactions/import-confirm/", {"account": str(fin["acc"].pk), "rows": rows}, format="json"
        ).json()["created"]
        == 1
    )
    assert (
        c.post(
            "/api/v1/transactions/import-confirm/", {"account": str(fin["acc"].pk), "rows": rows}, format="json"
        ).json()["created"]
        == 0
    )
    assert Transaction.objects.get().category.name == "Аренда"


def test_finance_hidden_without_permission(fin, make_user, client_for):
    sales = make_user("s1", role="sales")
    assert client_for(sales).get("/api/v1/finance/pnl/").status_code in (400, 403)
    fin_user = make_user("f1", role="finance")
    assert client_for(fin_user).get("/api/v1/finance/forecast/").status_code == 200
