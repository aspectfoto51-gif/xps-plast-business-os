"""Перенос данных (этап 4): предпросмотр, дубли, ошибки, начальные остатки, права; проверка восстановления."""

import io
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command

from apps.catalog.models import Material
from apps.dataimport import services
from apps.finance.models import PlannedPayment
from apps.inventory.services import on_hand
from apps.procurement.models import Supplier
from apps.sales.models import Customer


def csv(text):
    return text.strip().encode("utf-8")


def test_suppliers_then_materials_with_opening_stock(org, make_user):
    owner = make_user("owner")
    sup = csv("Название;ИНН;Срок поставки, дн.\nООО «КомпозитСнаб»;7701234567;10")
    services.confirm(org, owner, "suppliers", "s.csv", sup)
    assert Supplier.objects.get(organization=org).lead_time_days == 10
    data = csv(
        """
Артикул *;Название *;Тип;Единица;Учётная цена, ₽;Начальный остаток;Поставщик
FRP-12;Лист FRP;FRP-лист;м²;290;1 200,5;ООО КомпозитСнаб
XPS-100;Плита;ЭППС;м2;300;;
FRP-12;Дубль в файле;;;;;
BAD;Плохой;;литры;-5;;Неизвестный
"""
    )
    p = services.preview(org, "materials", "m.csv", data)
    assert [r["status"] for r in p["rows"]] == ["ok", "ok", "duplicate", "error"]
    assert Material.objects.count() == 0, "предпросмотр ничего не сохраняет"
    res = services.confirm(org, owner, "materials", "m.csv", data)
    assert res == {"created": 2, "skipped_duplicates": 1, "skipped_errors": 1}
    frp = Material.objects.get(sku="FRP-12")
    assert frp.unit == "m2" and frp.kind == "frp" and frp.supplier.name == "ООО «КомпозитСнаб»"
    assert on_hand(frp.pk) == Decimal("1200.5")
    # повторная загрузка того же файла не создаёт дублей
    assert services.confirm(org, owner, "materials", "m.csv", data)["created"] == 0


def test_customers_duplicates_by_inn_and_name(org, make_user):
    owner = make_user("owner")
    Customer.objects.create(organization=org, name="ООО «СтройМонтаж»", inn="7702345678")
    data = csv(
        '''
Клиент,ИНН,Тип,Менеджер (логин)
"ООО ""Строймонтаж""",,юрлицо,
Новый клиент,7702345678,юрлицо,
Иванов Иван,,физлицо,nobody
Ок клиент,500100732259,физлицо,owner
'''
    )
    p = services.preview(org, "customers", "c.csv", data)
    assert [r["status"] for r in p["rows"]] == ["duplicate", "duplicate", "error", "ok"]
    services.confirm(org, owner, "customers", "c.csv", data)
    c = Customer.objects.get(name="Ок клиент")
    assert c.kind == "person" and c.manager == owner


def test_planned_payments_and_xlsx_template(org, make_user):
    owner = make_user("owner")
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(services.template("planned")))
    head = [c.value for c in wb.active[1]]
    assert head[0] == "Дата *" and "Статья" in head
    # шаблон с примером загружается как есть
    res = services.confirm(org, owner, "planned", "t.xlsx", services.template("planned"))
    assert res["created"] == 1
    pp = PlannedPayment.objects.get()
    assert pp.direction == "out" and pp.amount == Decimal("180000") and pp.category.name == "Аренда"


def test_missing_required_column(org):
    from apps.core.exceptions import BusinessRuleError

    with pytest.raises(BusinessRuleError, match="Артикул"):
        services.preview(org, "materials", "m.csv", csv("Название\nX"))


def test_api_owner_only(org, make_user, client_for):
    owner, sales = make_user("owner"), make_user("s", "sales")
    f = SimpleUploadedFile("s.csv", csv("Название\nПоставщик 1"), content_type="text/csv")
    assert client_for(sales).post("/api/v1/data-import/suppliers/preview/", {"file": f}).status_code == 403
    f.seek(0)
    r = client_for(owner).post("/api/v1/data-import/suppliers/preview/", {"file": f})
    assert r.status_code == 200 and r.json()["ok"] == 1
    assert client_for(owner).get("/api/v1/data-import/materials/template/").status_code == 200
    assert len(client_for(owner).get("/api/v1/data-import/").json()) == 5


def test_check_restore_passes_on_clean_db(org, make_user, capsys):
    make_user("owner")
    make_user("s", "sales")
    call_command("check_restore")
    out = capsys.readouterr().out
    assert "критических ошибок нет" in out


def test_bootstrap_idempotent(db, capsys):
    call_command("bootstrap", org="ООО Тест", username="boss", password="pass-pass-123")
    call_command("bootstrap", org="ООО Тест", username="boss")
    from apps.identity.models import User

    u = User.objects.get(username="boss")
    assert u.is_owner and u.check_password("pass-pass-123")
