from datetime import timedelta

from django.utils import timezone


def test_healthz(client, db):
    assert client.get("/healthz").json() == {"status": "ok"}


def test_readyz_backup_age(client, db, tmp_path, monkeypatch):
    f = tmp_path / "last_backup"
    monkeypatch.setenv("BACKUP_STATUS_FILE", str(f))
    f.write_text((timezone.now() - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ"))
    r = client.get("/readyz").json()
    assert r["backup_age_hours"] == 2.0 and r["db"] == "ok"
    f.write_text((timezone.now() - timedelta(hours=30)).strftime("%Y-%m-%dT%H:%M:%SZ"))
    r = client.get("/readyz")
    assert r.status_code == 503 and r.json()["status"] == "degraded"


def test_anonymous_gets_auth_error_not_500(client, db):
    for url in ("/api/v1/orders/", "/api/v1/tasks/", "/api/v1/finance/summary/", "/api/v1/data-import/"):
        assert client.get(url).status_code in (401, 403), url
