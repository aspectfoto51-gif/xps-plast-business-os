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
