from decimal import Decimal as D

import pytest

from apps.strategy.progress import kpi_progress, task_progress


class TestKpiProgress:
    def test_increase_with_base(self):
        p = kpi_progress(D(200), D(1200), D(700), "increase")
        assert p.status == "ok" and p.percent == D("50.0") and p.bar == D("50.0")

    def test_over_100_percent_bar_capped(self):
        p = kpi_progress(D(0), D(100), D(150), "increase")
        assert p.percent == D("150.0") and p.bar == D(100)

    def test_no_base_absolute(self):
        assert kpi_progress(None, D(1000000), D(250000), "increase").percent == D("25.0")

    def test_decrease(self):
        assert kpi_progress(D(10), D(2), D(6), "decrease").percent == D("50.0")

    def test_zero_denominator_shows_status(self):
        p = kpi_progress(D(100), D(100), D(120), "increase")
        assert p.status == "achieved" and p.percent is None

    def test_unknown_fact_is_not_zero(self):
        p = kpi_progress(D(0), D(100), None, "increase")
        assert p.status == "no_data" and p.percent is None


def test_task_progress_weights():
    assert task_progress([(D(1), True), (D(1), False), (D(2), True)]) == D("75.0")
    assert task_progress([]) is None


@pytest.mark.django_db
class TestStrategyAccess:
    """AC-01: сотрудник не открывает стратегию даже прямым API-запросом."""

    def test_employee_cannot_read_goals(self, make_user, client_for):
        owner = make_user("owner")
        c = client_for(owner)
        r = c.post("/api/v1/goals/", {"title": "Выручка", "owner": owner.pk}, format="json")
        assert r.status_code == 201, r.data
        goal_id = r.data["id"]
        emp = client_for(make_user("sales", role="sales"))
        assert emp.get("/api/v1/goals/").status_code == 403
        assert emp.get(f"/api/v1/goals/{goal_id}/").status_code == 403

    def test_two_owners_share_plan_but_have_own_tasks(self, make_user, client_for):
        a, b = make_user("a"), make_user("b")
        ca, cb = client_for(a), client_for(b)
        g = ca.post("/api/v1/goals/", {"title": "Цель", "owner": a.pk}, format="json").data
        ca.post("/api/v1/tasks/", {"title": "Задача A", "type": "strategic", "goal": g["id"]}, format="json")
        cb.post("/api/v1/tasks/", {"title": "Задача B", "type": "strategic", "goal": g["id"]}, format="json")
        assert cb.get(f"/api/v1/goals/{g['id']}/").status_code == 200
        mine_a = [t["title"] for t in ca.get("/api/v1/tasks/?mine=1").data["results"]]
        mine_b = [t["title"] for t in cb.get("/api/v1/tasks/?mine=1").data["results"]]
        assert mine_a == ["Задача A"] and mine_b == ["Задача B"]

    def test_strategic_task_hidden_from_employee(self, make_user, client_for):
        owner = make_user("owner")
        t = client_for(owner).post("/api/v1/tasks/", {"title": "Секрет", "type": "strategic"}, format="json").data
        emp = client_for(make_user("m", role="production"))
        assert emp.get(f"/api/v1/tasks/{t['id']}/").status_code == 404
        assert all(x["id"] != t["id"] for x in emp.get("/api/v1/tasks/?search=Секрет").data["results"])

    def test_plan_change_requires_reason_and_creates_version(self, make_user, client_for):
        owner = make_user("owner")
        c = client_for(owner)
        g = c.post("/api/v1/goals/", {"title": "Цель", "owner": owner.pk, "target_value": "100"}, format="json").data
        r = c.patch(f"/api/v1/goals/{g['id']}/", {"target_value": "200", "version": g["version"]}, format="json")
        assert r.status_code == 400 and "reason" in r.data["field_errors"]
        r = c.patch(
            f"/api/v1/goals/{g['id']}/",
            {"target_value": "200", "version": g["version"], "reason": "Новый станок"},
            format="json",
        )
        assert r.status_code == 200 and r.data["plan_version"] == 2
        versions = c.get(f"/api/v1/goals/{g['id']}/versions/").data
        assert [v["number"] for v in versions] == [2, 1]

    def test_other_organization_is_invisible(self, make_user, client_for, org):
        from apps.identity.models import Organization, Role

        other = Organization.objects.create(name="Чужая")
        Role.objects.create(organization=other, code="owner", name="Собственник", permissions=["*"])
        stranger = make_user("x", organization=other)
        owner = make_user("owner")
        g = client_for(owner).post("/api/v1/goals/", {"title": "Наша", "owner": owner.pk}, format="json").data
        assert client_for(stranger).get(f"/api/v1/goals/{g['id']}/").status_code == 404
