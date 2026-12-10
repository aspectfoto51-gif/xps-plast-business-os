from datetime import date

import pytest

from apps.notifications.models import Notification
from apps.tasks.calendar import WorkCalendar
from apps.tasks.models import Task


@pytest.fixture
def owner(make_user):
    return make_user("owner")


def create(client, **data):
    data.setdefault("type", "department")
    r = client.post("/api/v1/tasks/", data, format="json")
    assert r.status_code == 201, r.data
    return r.data


@pytest.mark.django_db
class TestTasks:
    def test_quick_create_defaults_to_current_user(self, owner, client_for):
        t = create(client_for(owner), title="Быстрая")
        assert t["assignee"] == owner.pk and t["number"] == 1 and t["status"] == "todo"

    def test_version_conflict(self, owner, client_for):
        c = client_for(owner)
        t = create(c, title="A")
        assert (
            c.patch(f"/api/v1/tasks/{t['id']}/", {"title": "B", "version": t["version"]}, format="json").status_code
            == 200
        )
        r = c.patch(f"/api/v1/tasks/{t['id']}/", {"title": "C", "version": t["version"]}, format="json")
        assert r.status_code == 409 and r.data["code"] == "version_conflict"

    def test_cancel_requires_reason(self, owner, client_for):
        c = client_for(owner)
        t = create(c, title="A")
        r = c.patch(f"/api/v1/tasks/{t['id']}/", {"status": "cancelled", "version": 1}, format="json")
        assert r.status_code == 400 and "cancel_reason" in r.data["field_errors"]

    def test_done_sets_actual_dates(self, owner, client_for):
        c = client_for(owner)
        t = create(c, title="A")
        r = c.patch(f"/api/v1/tasks/{t['id']}/", {"status": "done", "version": 1}, format="json")
        assert r.data["actual_end"] is not None

    def test_archive_and_restore(self, owner, client_for):
        c = client_for(owner)
        t = create(c, title="A")
        assert c.delete(f"/api/v1/tasks/{t['id']}/").status_code == 204
        assert c.get(f"/api/v1/tasks/{t['id']}/").status_code == 404
        assert c.post(f"/api/v1/tasks/{t['id']}/restore/").status_code == 200

    def test_employee_cannot_edit_foreign_task(self, owner, make_user, client_for):
        t = create(client_for(owner), title="Чужая")
        emp = client_for(make_user("m", role="production"))
        r = emp.patch(f"/api/v1/tasks/{t['id']}/", {"title": "x", "version": 1}, format="json")
        assert r.status_code == 403

    def test_assignment_notifies_once(self, owner, make_user, client_for):
        worker = make_user("w", role="production")
        create(client_for(owner), title="Сделать", assignee=str(worker.pk))
        assert Notification.objects.filter(user=worker, kind="task_assigned").count() == 1


@pytest.mark.django_db
class TestDependencies:
    """AC-02: перенос показывает зависимые задачи и конфликт; цикл отклоняется; меняется только выбранная."""

    def test_preview_and_only_selected_changes(self, owner, client_for):
        c = client_for(owner)
        a = create(c, title="Станок", planned_start="2027-03-01", planned_end="2027-03-05")
        b = create(c, title="Запуск", planned_start="2027-03-08", planned_end="2027-03-10")
        assert (
            c.post(
                "/api/v1/task-dependencies/", {"predecessor": a["id"], "successor": b["id"]}, format="json"
            ).status_code
            == 201
        )
        prev = c.post(
            f"/api/v1/tasks/{a['id']}/preview-reschedule/",
            {"planned_start": "2027-03-01", "planned_end": "2027-03-12"},
            format="json",
        ).data
        assert [x["task"]["title"] for x in prev["conflicts"]] == ["Запуск"]
        assert str(prev["conflicts"][0]["required_start"]) == "2027-03-15"  # пт 12 → пн 15
        assert Task.objects.get(pk=a["id"]).planned_end == date(2027, 3, 5)  # preview ничего не пишет

        c.patch(f"/api/v1/tasks/{a['id']}/", {"planned_end": "2027-03-12", "version": a["version"]}, format="json")
        assert Task.objects.get(pk=b["id"]).planned_start == date(2027, 3, 8)  # зависимая не сдвинута молча

    def test_cycle_rejected(self, owner, client_for):
        c = client_for(owner)
        a, b, d = (create(c, title=n) for n in "ABD")
        link = lambda p, s: c.post(
            "/api/v1/task-dependencies/", {"predecessor": p["id"], "successor": s["id"]}, format="json"
        )
        assert link(a, b).status_code == 201
        assert link(b, d).status_code == 201
        r = link(d, a)
        assert r.status_code == 400 and r.data["code"] == "dependency_cycle"

    def test_history_recorded(self, owner, client_for):
        c = client_for(owner)
        a = create(c, title="A", planned_end="2027-03-05")
        c.patch(
            f"/api/v1/tasks/{a['id']}/",
            {"planned_end": "2027-03-09", "version": 1, "reason": "Задержка"},
            format="json",
        )
        events = c.get(f"/api/v1/audit-events/?entity_id={a['id']}").data["results"]
        upd = [e for e in events if e["action"] == "update"][0]
        assert upd["changes"]["planned_end"] == {"before": "2027-03-05", "after": "2027-03-09"}
        assert upd["reason"] == "Задержка"


@pytest.mark.django_db
def test_work_calendar_holidays(org):
    from apps.tasks.models import Holiday

    Holiday.objects.create(organization=org, date=date(2027, 1, 4), name="Каникулы")
    cal = WorkCalendar(org.pk)
    assert cal.add_workdays(date(2027, 1, 1), 1) == date(2027, 1, 5)  # пт → (сб, вс, пн-праздник) → вт
