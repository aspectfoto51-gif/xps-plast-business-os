import pyotp
import pytest
from rest_framework.test import APIClient

from apps.identity.models import User
from apps.tasks.models import Task

PASSWORD = "x" * 12


@pytest.mark.django_db
class TestMfa:
    def test_owner_must_setup_mfa_then_login_needs_code(self, make_user, settings):
        settings.MFA_REQUIRED_FOR_OWNERS = True
        owner = make_user("owner")
        c = APIClient()
        r = c.post("/api/v1/auth/login/", {"username": "owner", "password": PASSWORD}, format="json")
        assert r.status_code == 200 and r.data["mfa_setup_required"] is True
        assert c.get("/api/v1/tasks/").json()["code"] == "mfa_setup_required"

        secret = c.post("/api/v1/auth/mfa/setup/").data["secret"]
        bad = c.post("/api/v1/auth/mfa/enable/", {"code": "000000"}, format="json")
        assert bad.status_code == 400
        ok = c.post("/api/v1/auth/mfa/enable/", {"code": pyotp.TOTP(secret).now()}, format="json")
        assert ok.status_code == 200 and ok.data["mfa_enabled"] is True
        assert c.get("/api/v1/tasks/").status_code == 200

        c2 = APIClient()
        step1 = c2.post("/api/v1/auth/login/", {"username": "owner", "password": PASSWORD}, format="json").data
        assert step1["mfa_required"] is True
        assert c2.get("/api/v1/auth/me/").status_code == 403
        r = c2.post(
            "/api/v1/auth/mfa/verify/",
            {"mfa_token": step1["mfa_token"], "code": pyotp.TOTP(secret).now()},
            format="json",
        )
        assert r.status_code == 200 and r.data["id"] == str(owner.pk)

    def test_employee_not_forced(self, make_user, settings):
        settings.MFA_REQUIRED_FOR_OWNERS = True
        make_user("sales", role="sales")
        c = APIClient()
        c.post("/api/v1/auth/login/", {"username": "sales", "password": PASSWORD}, format="json")
        assert c.get("/api/v1/tasks/").status_code == 200


@pytest.mark.django_db
class TestStaffLifecycle:
    """AC-07: деактивированный не входит; задачи переданы; авторство сохранено."""

    def test_invite_accept_and_deactivate(self, make_user, client_for):
        owner = make_user("owner")
        c = client_for(owner)
        inv = c.post("/api/v1/staff/invite/", {"first_name": "Иван", "roles": ["production"]}, format="json").data
        token = inv["link"].rsplit("/", 1)[1]
        anon = APIClient()
        assert anon.get(f"/api/v1/auth/invitations/{token}/").data["first_name"] == "Иван"
        r = anon.post(
            f"/api/v1/auth/invitations/{token}/", {"username": "ivan", "password": "Sl0zhnyi-parol"}, format="json"
        )
        assert r.status_code == 201
        assert (
            APIClient()
            .post(
                f"/api/v1/auth/invitations/{token}/", {"username": "ivan2", "password": "Sl0zhnyi-parol"}, format="json"
            )
            .status_code
            == 400
        )  # ссылка одноразовая

        ivan = User.objects.get(username="ivan")
        assert ivan.has_code("production.edit")
        t = client_for(ivan).post("/api/v1/tasks/", {"title": "Его задача"}, format="json").data
        heir = make_user("heir", role="production")

        r = c.post(f"/api/v1/staff/{ivan.pk}/deactivate/", {}, format="json")
        assert r.status_code == 400 and r.data["code"] == "reassign_required"
        r = c.post(f"/api/v1/staff/{ivan.pk}/deactivate/", {"reassign_to": str(heir.pk)}, format="json")
        assert r.status_code == 200
        task = Task.objects.get(pk=t["id"])
        assert task.assignee == heir and task.initiator == ivan  # авторство сохранено
        login = APIClient().post(
            "/api/v1/auth/login/", {"username": "ivan", "password": "Sl0zhnyi-parol"}, format="json"
        )
        assert login.status_code == 400

    def test_employee_cannot_manage_staff(self, make_user, client_for):
        emp = make_user("e", role="sales")
        assert client_for(emp).get("/api/v1/staff/").status_code == 403

    def test_password_reset_link(self, make_user, client_for):
        owner = make_user("owner")
        emp = make_user("e", role="sales")
        link = client_for(owner).post(f"/api/v1/staff/{emp.pk}/reset-password-link/").data["link"]
        uid, token = link.split("/")[-2:]
        r = APIClient().post(
            f"/api/v1/auth/password-reset/{uid}/{token}/", {"password": "Novyi-parol-123"}, format="json"
        )
        assert r.status_code == 200
        emp.refresh_from_db()
        assert emp.check_password("Novyi-parol-123")


class TestForgotPassword:
    """«Забыл пароль» на странице входа."""

    @pytest.fixture(autouse=True)
    def _clean_cache(self):
        from django.core.cache import cache

        cache.clear()

    def _request(self, login, capture):
        with capture(execute=True):
            return APIClient().post("/api/v1/auth/password-reset/", {"login": login}, format="json")

    def _link_from_mail(self, mailoutbox):
        assert len(mailoutbox) == 1
        line = next(w for w in mailoutbox[0].body.split() if "/reset-password/" in w)
        return line.split("/")[-2:]

    def test_by_username_sends_email_and_link_works(
        self, make_user, mailoutbox, django_capture_on_commit_callbacks, settings
    ):
        settings.CELERY_TASK_ALWAYS_EAGER = True
        emp = make_user("ivan", role="sales")
        emp.email = "ivan@example.ru"
        emp.save()
        r = self._request("IVAN", django_capture_on_commit_callbacks)
        assert r.status_code == 200 and r.data == {"ok": True}
        uid, token = self._link_from_mail(mailoutbox)
        r = APIClient().post(
            f"/api/v1/auth/password-reset/{uid}/{token}/", {"password": "Novyi-parol-123"}, format="json"
        )
        assert r.status_code == 200
        # ссылка одноразовая
        r = APIClient().post(
            f"/api/v1/auth/password-reset/{uid}/{token}/", {"password": "Drugoi-parol-456"}, format="json"
        )
        assert r.status_code == 400
        emp.refresh_from_db()
        assert emp.check_password("Novyi-parol-123")

    def test_by_email(self, make_user, mailoutbox, django_capture_on_commit_callbacks, settings):
        settings.CELERY_TASK_ALWAYS_EAGER = True
        emp = make_user("ivan", role="sales")
        emp.email = "ivan@example.ru"
        emp.save()
        self._request("Ivan@Example.ru", django_capture_on_commit_callbacks)
        assert mailoutbox[0].to == ["ivan@example.ru"]

    def test_unknown_login_same_answer_nothing_sent(self, mailoutbox, django_capture_on_commit_callbacks, db):
        r = self._request("nobody", django_capture_on_commit_callbacks)
        assert r.status_code == 200 and r.data == {"ok": True}
        assert mailoutbox == []

    def test_deactivated_gets_nothing(self, make_user, mailoutbox, django_capture_on_commit_callbacks, settings):
        from django.utils import timezone

        settings.CELERY_TASK_ALWAYS_EAGER = True
        emp = make_user("ivan", role="sales")
        emp.email, emp.is_active, emp.deactivated_at = "ivan@example.ru", False, timezone.now()
        emp.save()
        self._request("ivan", django_capture_on_commit_callbacks)
        assert mailoutbox == []

    def test_repeat_request_is_rate_limited(self, make_user, mailoutbox, django_capture_on_commit_callbacks, settings):
        settings.CELERY_TASK_ALWAYS_EAGER = True
        emp = make_user("ivan", role="sales")
        emp.email = "ivan@example.ru"
        emp.save()
        self._request("ivan", django_capture_on_commit_callbacks)
        self._request("ivan", django_capture_on_commit_callbacks)
        assert len(mailoutbox) == 1

    def test_telegram_channel(self, make_user, django_capture_on_commit_callbacks, settings, monkeypatch):
        settings.CELERY_TASK_ALWAYS_EAGER = True
        settings.TELEGRAM_BOT_TOKEN = "t"
        sent = []
        monkeypatch.setattr("apps.notifications.telegram.send_message", lambda chat, text: sent.append((chat, text)))
        emp = make_user("ivan", role="sales")
        emp.telegram_chat_id = "42"
        emp.save()
        self._request("ivan", django_capture_on_commit_callbacks)
        assert sent and sent[0][0] == "42" and "/reset-password/" in sent[0][1]

    def test_mfa_still_required_after_reset(self, make_user, mailoutbox, django_capture_on_commit_callbacks, settings):

        settings.CELERY_TASK_ALWAYS_EAGER = True
        owner = make_user("evgeny")
        owner.email, owner.mfa_enabled, owner.totp_secret = "e@example.ru", True, pyotp.random_base32()
        owner.save()
        self._request("evgeny", django_capture_on_commit_callbacks)
        uid, token = self._link_from_mail(mailoutbox)
        APIClient().post(f"/api/v1/auth/password-reset/{uid}/{token}/", {"password": "Novyi-parol-123"}, format="json")
        r = APIClient().post(
            "/api/v1/auth/login/", {"username": "evgeny", "password": "Novyi-parol-123"}, format="json"
        )
        assert r.data.get("mfa_required") is True

    def test_change_recovery_email_needs_password(self, make_user):
        emp = make_user("ivan", role="sales")
        c = APIClient()
        c.force_login(emp)
        r = c.put("/api/v1/auth/recovery/", {"email": "new@example.ru", "password": "wrong"}, format="json")
        assert r.status_code == 400
        r = c.put("/api/v1/auth/recovery/", {"email": "new@example.ru", "password": "x" * 12}, format="json")
        assert r.status_code == 200 and r.data["channels"] == ["email"]
        emp.refresh_from_db()
        assert emp.email == "new@example.ru"

    def test_recover_access_command(self, make_user):
        from io import StringIO

        from django.core.management import call_command

        owner = make_user("evgeny")
        owner.mfa_enabled, owner.totp_secret = True, "ABC"
        owner.save()
        out = StringIO()
        call_command("recover_access", "evgeny", "--reset-mfa", stdout=out)
        owner.refresh_from_db()
        assert not owner.mfa_enabled and "/reset-password/" in out.getvalue()
