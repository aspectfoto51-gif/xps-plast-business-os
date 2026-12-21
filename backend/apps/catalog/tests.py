"""Справочники заполняются из интерфейса: типы панелей, материалы, поставщики, счета, участки."""

import pytest

from apps.catalog.models import ProductType
from apps.production.models import Resource


@pytest.mark.django_db
def test_owner_fills_product_types_and_order_uses_them(org, make_user, client_for):
    owner = client_for(make_user("owner"))
    r = owner.post(
        "/api/v1/product-types/",
        {"name": "Стеновая XPS", "thicknesses_mm": [100, 50, 100], "base_price": "2500.00"},
        format="json",
    )
    assert r.status_code == 201, r.content
    assert r.json()["thicknesses_mm"] == [50, 100]
    assert [t["name"] for t in owner.get("/api/v1/product-types/").json()] == ["Стеновая XPS"]

    bad = owner.post("/api/v1/product-types/", {"name": "X", "thicknesses_mm": ["толстая"]}, format="json")
    assert bad.status_code == 400

    pt = ProductType.objects.get()
    upd = owner.patch(f"/api/v1/product-types/{pt.id}/", {"thicknesses_mm": [80], "version": pt.version}, format="json")
    assert upd.status_code == 200, upd.content
    assert upd.json()["thicknesses_mm"] == [80]

    pr = owner.patch(
        f"/api/v1/product-types/{pt.id}/",
        {"thickness_prices": {"80": "7 500,5", "100": ""}, "version": pt.version + 1},
        format="json",
    )
    assert pr.status_code == 200, pr.content
    assert pr.json()["thickness_prices"] == {"80": "7500.50"}


@pytest.mark.django_db
def test_sales_cannot_edit_product_types(org, make_user, client_for):
    sales = client_for(make_user("sales", role="sales"))
    assert sales.get("/api/v1/product-types/").status_code == 200
    assert sales.post("/api/v1/product-types/", {"name": "X"}, format="json").status_code == 403


@pytest.mark.django_db
def test_other_dictionaries_writable_from_ui(org, make_user, client_for):
    owner = client_for(make_user("owner"))
    sup = owner.post("/api/v1/suppliers/", {"name": "ПолиХим", "lead_time_days": 5}, format="json")
    assert sup.status_code == 201, sup.content
    mat = owner.post(
        "/api/v1/materials/",
        {"sku": "XPS-50", "name": "Плита ЭППС 50", "kind": "xps", "unit": "m2", "supplier": sup.json()["id"]},
        format="json",
    )
    assert mat.status_code == 201, mat.content
    acc = owner.post(
        "/api/v1/accounts/", {"name": "Расчётный", "kind": "bank", "opening_date": "2026-12-01"}, format="json"
    )
    assert acc.status_code == 201, acc.content


@pytest.mark.django_db
def test_resources_list_has_default_and_admin_can_add(org, make_user, client_for):
    owner = client_for(make_user("owner"))
    lst = owner.get("/api/v1/resources/").json()
    assert len(lst) == 1  # «Цех (общая мощность)» создаётся сам
    r = owner.post(
        "/api/v1/resources/", {"name": "Пресс 2", "hours_per_shift": "8", "shifts_per_day": 2}, format="json"
    )
    assert r.status_code == 201, r.content
    assert Resource.objects.filter(organization=org).count() == 2
    master = client_for(make_user("master", role="production"))
    assert master.post("/api/v1/resources/", {"name": "X"}, format="json").status_code == 403
