"""AC-07 (часть): повтор не дублирует уведомление, отказ Telegram не теряет внутреннее событие; привязка по коду."""

from unittest import mock

import pytest
from django.test import override_settings

from apps.notifications import delivery
from apps.notifications.models import Delivery, Notification
from apps.notifications.services import notify
from apps.notifications.telegram import SendError


@pytest.fixture
def user(make_user):
    u = make_user("owner")
    u.telegram_chat_id = "123"
    u.notify_settings = {"quiet_start": 0, "quiet_end": 0}  # без тихих часов
    u.save()
    return u


def test_repeat_notify_no_duplicate(user, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks():
        notify(user, kind="x", title="Т", dedup_key="k1")
        notify(user, kind="x", title="Т", dedup_key="k1")
    assert Notification.objects.filter(user=user).count() == 1
    assert Delivery.objects.filter(user=user).count() == 1


@override_settings(TELEGRAM_BOT_TOKEN="t")
def test_telegram_failure_keeps_internal_notification(user):
    n = notify(user, kind="x", title="Важно", dedup_key="k2", level="critical")
    d = Delivery.objects.get(notification=n)
    with mock.patch("apps.notifications.delivery.send_message", side_effect=SendError("502")):
        delivery._send(None, d, "текст")
    d.refresh_from_db()
    assert d.status == "failed" and "502" in d.error
    assert Notification.objects.filter(pk=n.pk, read_at__isnull=True).exists()


def test_no_token_marks_skipped(user):
    n = notify(user, kind="x", title="Т", dedup_key="k3")
    d = Delivery.objects.get(notification=n)
    delivery._send(None, d, "текст")
    d.refresh_from_db()
    assert d.status == "skipped"


def test_finance_details_hidden_in_telegram(user):
    n = notify(user, kind="signal.cash_gap", title="Риск кассового разрыва", body="минус 30 000 ₽", dedup_key="k4")
    assert "30 000" not in delivery.render(n)
    user.notify_settings = {**user.notify_settings, "telegram_finance_details": True}
    user.save()
    n.refresh_from_db()
    assert "30 000" in delivery.render(n)


@override_settings(TELEGRAM_WEBHOOK_SECRET="s3cret")
def test_link_by_one_time_code(make_user, client_for):
    u = make_user("linker", role="sales")
    code = client_for(u).post("/api/v1/auth/telegram/").json()["code"]
    from rest_framework.test import APIClient

    anon = APIClient()
    assert anon.post("/api/v1/telegram/webhook/wrong/", {}, format="json").status_code == 404
    with mock.patch("apps.notifications.views.send_message"):
        anon.post(
            "/api/v1/telegram/webhook/s3cret/",
            {"message": {"chat": {"id": 777}, "text": f"/start {code}"}},
            format="json",
        )
        u.refresh_from_db()
        assert u.telegram_chat_id == "777"
        anon.post(
            "/api/v1/telegram/webhook/s3cret/",
            {"message": {"chat": {"id": 888}, "text": f"/start {code}"}},
            format="json",
        )  # код одноразовый
    u.refresh_from_db()
    assert u.telegram_chat_id == "777"


def test_morning_digest_once_per_day(user):
    with (
        mock.patch("apps.notifications.delivery.local_now") as now,
        mock.patch("apps.notifications.delivery.send_message"),
        override_settings(TELEGRAM_BOT_TOKEN="t"),
    ):
        from datetime import datetime

        now.return_value = datetime(2026, 12, 14, 9, 5)  # понедельник 09:05
        assert delivery.send_digests() == 2  # утренний + еженедельный
        assert delivery.send_digests() == 0
