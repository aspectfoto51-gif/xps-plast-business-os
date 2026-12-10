from datetime import date, timedelta
from decimal import Decimal

from apps.finance.models import Account, PlannedPayment
from apps.notifications.models import Notification
from apps.signals.engine import run_rules
from apps.signals.models import Signal

TODAY = date.today()


def _gap(org):
    org.settings = {"cash_buffer": 0}
    org.save()
    Account.objects.create(organization=org, name="Банк", opening_balance=Decimal(10_000), opening_date=TODAY)
    return PlannedPayment.objects.create(
        organization=org, direction="out", amount=Decimal(50_000), date=TODAY + timedelta(days=3)
    )


def test_signal_resolves_when_condition_gone(org, make_user):
    owner = make_user("owner")
    pp = _gap(org)
    run_rules(org)
    s = Signal.objects.get(rule="cash_gap")
    assert s.status == "open" and s.level == "critical"
    assert Notification.objects.filter(user=owner, kind="signal.cash_gap").count() == 1
    pp.status = "cancelled"
    pp.save()
    run_rules(org)
    s.refresh_from_db()
    assert s.status == "resolved"
    pp.status = "open"
    pp.save()
    run_rules(org)  # риск вернулся — новое уведомление
    assert Notification.objects.filter(user=owner, kind="signal.cash_gap").count() == 2


def test_signal_visibility_and_manual_dismiss(org, make_user, client_for):
    owner, sales = make_user("owner"), make_user("sales", role="sales")
    _gap(org)
    run_rules(org)
    assert not [x for x in client_for(sales).get("/api/v1/signals/").json()["results"] if x["rule"] == "cash_gap"]
    assert not Notification.objects.filter(user=sales, kind="signal.cash_gap").exists()
    s = Signal.objects.get(rule="cash_gap")
    c = client_for(owner)
    assert c.post(f"/api/v1/signals/{s.pk}/dismiss/").status_code == 400
    assert c.post(f"/api/v1/signals/{s.pk}/dismiss/", {"reason": "кредитная линия"}).status_code == 200
    run_rules(org)
    s.refresh_from_db()
    assert s.status == "dismissed"


def test_no_accounts_means_insufficient_data(org, make_user):
    make_user("owner")
    run_rules(org)
    assert Signal.objects.filter(key="data:finance_accounts", level="info").exists()
