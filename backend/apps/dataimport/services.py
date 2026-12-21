"""Перенос данных из прежнего учёта (этап 4 ТЗ): клиенты, поставщики, материалы с остатками,
денежные счета и открытые долги. Импорт идёт через предпросмотр; подтверждение повторно
проверяет тот же файл и сохраняет только корректные строки одной транзакцией."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from django.db import transaction

from apps.core.exceptions import BusinessRuleError
from apps.finance.services import _parse_rows, _to_date

MAX_ROWS = 5000


@dataclass
class Col:
    key: str
    title: str
    aliases: tuple[str, ...] = ()
    required: bool = False
    parse: str = "text"  # text | decimal | int | date | bool | choice
    choices: dict[str, str] = field(default_factory=dict)  # подпись в файле (нижний регистр) -> значение
    example: str = ""
    hint: str = ""

    def names(self):
        return {self.title.lower(), self.key.lower(), *(a.lower() for a in self.aliases)}


@dataclass
class Kind:
    code: str
    title: str
    description: str
    cols: list[Col]
    duplicate: Callable  # (org, data, seen) -> str | None
    create: Callable  # (org, user, data) -> None
    validate: Callable | None = None  # (org, data) -> list[str]


def _dec(v):
    if v in (None, ""):
        return None
    try:
        return Decimal(str(v).replace("\xa0", "").replace(" ", "").replace(",", "."))
    except InvalidOperation:
        raise ValueError("не число") from None


def _parse(col: Col, raw):
    s = "" if raw is None else str(raw).strip()
    if s == "":
        return None
    if col.parse == "decimal":
        return _dec(raw)
    if col.parse == "int":
        d = _dec(raw)
        if d is None or d != d.to_integral_value() or d < 0:
            raise ValueError("нужно целое число ≥ 0")
        return int(d)
    if col.parse == "date":
        d = _to_date(raw)
        if d is None:
            raise ValueError("дата в формате ДД.ММ.ГГГГ")
        return d
    if col.parse == "bool":
        if s.lower() in ("да", "yes", "1", "true", "+"):
            return True
        if s.lower() in ("нет", "no", "0", "false", "-"):
            return False
        raise ValueError("да или нет")
    if col.parse == "choice":
        v = col.choices.get(s.lower())
        if v is None:
            raise ValueError("укажите " + (col.hint or ", ".join(sorted(col.choices))))
        return v
    return s


# ---------- описания видов данных ----------


def _norm(s):
    return " ".join((s or "").lower().replace("«", "").replace("»", "").replace('"', "").split())


def _customer_dup(org, d, seen):
    from apps.sales.models import Customer

    keys = [("name", _norm(d["name"]))]
    if d.get("inn"):
        keys.append(("inn", d["inn"]))
    for k in keys:
        if k in seen:
            return "повтор в файле"
    seen.update(keys)
    qs = Customer.objects.filter(organization=org)
    if d.get("inn") and qs.filter(inn=d["inn"]).exists():
        return "клиент с таким ИНН уже есть"
    if any(_norm(n) == keys[0][1] for n in qs.values_list("name", flat=True)):
        return "клиент с таким названием уже есть"
    return None


def _user_by_login(org, login):
    from apps.identity.models import User

    return User.objects.filter(organization=org, username__iexact=login, is_active=True).first() if login else None


def _customer_validate(org, d):
    errs = []
    if d.get("inn") and (not d["inn"].isdigit() or len(d["inn"]) not in (10, 12)):
        errs.append("ИНН: 10 или 12 цифр")
    if d.get("manager") and not _user_by_login(org, d["manager"]):
        errs.append(f"менеджер «{d['manager']}» не найден")
    return errs


def _customer_create(org, user, d):
    from apps.sales.models import Customer

    Customer.objects.create(
        organization=org,
        kind=d.get("kind") or "company",
        name=d["name"],
        inn=d.get("inn") or "",
        phone=d.get("phone") or "",
        email=d.get("email") or "",
        source=d.get("source") or "Перенос данных",
        manager=_user_by_login(org, d.get("manager")),
        notes=d.get("notes") or "",
        created_by=user,
        updated_by=user,
    )


def _supplier_dup(org, d, seen):
    from apps.procurement.models import Supplier

    k = _norm(d["name"])
    if k in seen:
        return "повтор в файле"
    seen.add(k)
    if any(_norm(n) == k for n in Supplier.objects.filter(organization=org).values_list("name", flat=True)):
        return "поставщик с таким названием уже есть"
    return None


def _supplier_create(org, user, d):
    from apps.procurement.models import Supplier

    Supplier.objects.create(
        organization=org,
        name=d["name"],
        inn=d.get("inn") or "",
        contact_person=d.get("contact") or "",
        phone=d.get("phone") or "",
        email=d.get("email") or "",
        lead_time_days=d.get("lead_time_days") or 7,
        terms=d.get("terms") or "",
        created_by=user,
        updated_by=user,
    )


def _material_dup(org, d, seen):
    from apps.catalog.models import Material

    k = d["sku"].lower()
    if k in seen:
        return "повтор артикула в файле"
    seen.add(k)
    if Material.objects.filter(organization=org, sku__iexact=d["sku"]).exists():
        return "материал с таким артикулом уже есть"
    return None


def _supplier_by_name(org, name):
    from apps.procurement.models import Supplier

    if not name:
        return None
    return next((s for s in Supplier.objects.filter(organization=org) if _norm(s.name) == _norm(name)), None)


def _material_validate(org, d):
    errs = []
    for k, label in (("price", "цена"), ("min_stock", "мин. запас"), ("target_stock", "целевой запас")):
        if d.get(k) is not None and d[k] < 0:
            errs.append(f"{label} не может быть отрицательной")
    if d.get("opening_stock") is not None and d["opening_stock"] < 0:
        errs.append("начальный остаток не может быть отрицательным")
    if d.get("pack_size") is not None and d["pack_size"] <= 0:
        errs.append("кратность больше 0")
    if d.get("supplier") and not _supplier_by_name(org, d["supplier"]):
        errs.append(f"поставщик «{d['supplier']}» не найден — сначала загрузите поставщиков")
    return errs


def _material_create(org, user, d):
    from apps.catalog.models import Material
    from apps.inventory import services as stock

    m = Material.objects.create(
        organization=org,
        sku=d["sku"],
        name=d["name"],
        kind=d.get("kind") or "other",
        unit=d.get("unit") or "pcs",
        price=d.get("price"),
        min_stock=d.get("min_stock") or 0,
        target_stock=d.get("target_stock") or 0,
        lead_time_days=d.get("lead_time_days") or 7,
        pack_size=d.get("pack_size") or 1,
        supplier=_supplier_by_name(org, d.get("supplier")),
        created_by=user,
        updated_by=user,
    )
    if d.get("opening_stock"):
        stock.create_and_post(
            org,
            material=m,
            kind="adjustment",
            quantity=d["opening_stock"],
            user=user,
            comment="Начальный остаток (перенос данных)",
        )


def _account_dup(org, d, seen):
    from apps.finance.models import Account

    k = _norm(d["name"])
    if k in seen:
        return "повтор в файле"
    seen.add(k)
    if any(_norm(n) == k for n in Account.objects.filter(organization=org).values_list("name", flat=True)):
        return "счёт с таким названием уже есть"
    return None


def _account_create(org, user, d):
    from apps.finance.models import Account

    Account.objects.create(
        organization=org,
        name=d["name"],
        kind=d.get("kind") or "bank",
        opening_balance=d.get("opening_balance") or 0,
        opening_date=d.get("opening_date") or date.today(),
        created_by=user,
        updated_by=user,
    )


def _category(org, name, direction):
    from apps.finance.models import Category
    from apps.finance.services import ensure_categories

    ensure_categories(org)
    if not name:
        return None
    return Category.objects.filter(organization=org, name__iexact=name, direction=direction).first()


def _planned_validate(org, d):
    errs = []
    if d.get("amount") is not None and d["amount"] <= 0:
        errs.append("сумма больше 0")
    if d.get("category") and d.get("direction") and not _category(org, d["category"], d["direction"]):
        errs.append(f"статья «{d['category']}» не найдена для этого направления")
    return errs


def _planned_dup(org, d, seen):
    from apps.finance.models import PlannedPayment

    k = (d["date"], d["direction"], d["amount"], _norm(d.get("counterparty")))
    if k in seen:
        return "повтор в файле"
    seen.add(k)
    exists = PlannedPayment.objects.filter(
        organization=org,
        date=d["date"],
        direction=d["direction"],
        amount=d["amount"],
        counterparty__iexact=d.get("counterparty") or "",
    ).exclude(status="cancelled")
    return "такой платёж уже есть в календаре" if exists.exists() else None


def _planned_create(org, user, d):
    from apps.finance.models import PlannedPayment

    PlannedPayment.objects.create(
        organization=org,
        direction=d["direction"],
        amount=d["amount"],
        date=d["date"],
        original_date=d["date"],
        category=_category(org, d.get("category"), d["direction"]),
        counterparty=d.get("counterparty") or "",
        mandatory=True if d.get("mandatory") is None else d["mandatory"],
        confidence="confirmed" if d.get("confirmed") in (None, True) else "probable",
        comment=d.get("comment") or "Перенос данных",
        created_by=user,
        updated_by=user,
    )


def _thicknesses(text) -> list[int]:
    import re

    if not text:
        return []
    out = set()
    for part in re.split(r"[;,/\s]+", str(text).replace("мм", " ")):
        if not part:
            continue
        if not part.isdigit() or int(part) <= 0:
            raise ValueError(f"толщина «{part}» — нужно целое число мм")
        out.add(int(part))
    return sorted(out)


def _thickness_prices(text) -> dict[str, str]:
    """«20: 5500; 30: 6500» -> {"20": "5500.00", "30": "6500.00"}."""
    import re

    out = {}
    if not text:
        return out
    for part in re.split(r"[;\n]+", str(text)):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"(\d+)\s*(?:мм)?\s*[:=—-]\s*([\d\s\xa0.,]+)\s*(?:₽|руб\.?)?", part)
        if not m:
            raise ValueError(f"«{part}» — пишите «толщина: цена», например 50: 7500")
        out[str(int(m.group(1)))] = str(_dec(m.group(2)).quantize(Decimal("0.01")))
    return out


def _ptype_dup(org, d, seen):
    from apps.catalog.models import ProductType

    k = _norm(d["name"])
    if k in seen:
        return "повтор названия в файле"
    seen.add(k)
    if any(_norm(p.name) == k for p in ProductType.objects.filter(organization=org, archived_at__isnull=True)):
        return "тип панели с таким названием уже есть"
    return None


def _ptype_validate(org, d):
    errs = []
    try:
        ts = _thicknesses(d.get("thicknesses"))
    except ValueError as e:
        errs.append(str(e))
        ts = []
    try:
        prices = _thickness_prices(d.get("thickness_prices"))
        extra = [t for t in prices if int(t) not in ts]
        if extra:
            errs.append(f"цены для толщин, которых нет в списке толщин: {', '.join(extra)}")
    except ValueError as e:
        errs.append(str(e))
    for a, b, label in (("min_length_mm", "max_length_mm", "длина"), ("min_width_mm", "max_width_mm", "ширина")):
        if d.get(a) is not None and d.get(b) is not None and d[a] > d[b]:
            errs.append(f"{label}: минимум больше максимума")
    return errs


def _ptype_create(org, user, d):
    from apps.catalog.models import ProductType

    dims = ("min_length_mm", "max_length_mm", "min_width_mm", "max_width_mm")
    fields = {k: d[k] for k in dims if d.get(k) is not None}
    ProductType.objects.create(
        organization=org,
        name=d["name"],
        technology=d.get("technology") or "",
        thicknesses_mm=_thicknesses(d.get("thicknesses")),
        thickness_prices=_thickness_prices(d.get("thickness_prices")),
        base_price=d.get("base_price"),
        created_by=user,
        updated_by=user,
        **fields,
    )


MATERIAL_KINDS = {
    "frp": "frp",
    "frp-лист": "frp",
    "лист frp": "frp",
    "эппс": "xps",
    "xps": "xps",
    "клей": "glue",
    "закладные": "insert",
    "упаковка": "packaging",
    "прочее": "other",
    "плёнка": "packaging",
}
UNITS = {
    "м2": "m2",
    "м²": "m2",
    "кв.м": "m2",
    "кв. м": "m2",
    "кг": "kg",
    "шт": "pcs",
    "шт.": "pcs",
    "м": "m",
    "п.м": "m",
    "л": "l",
}

KINDS: dict[str, Kind] = {
    k.code: k
    for k in [
        Kind(
            "suppliers",
            "Поставщики",
            "Загружайте первыми: на них ссылаются материалы.",
            [
                Col("name", "Название", ("поставщик", "наименование"), True, example="ООО «КомпозитСнаб»"),
                Col("inn", "ИНН", example="7701234567"),
                Col("contact", "Контактное лицо", ("контакт",), example="Сергей Петров"),
                Col("phone", "Телефон", example="+7 900 000-00-00"),
                Col("email", "Email", ("почта", "e-mail"), example="zakaz@example.ru"),
                Col("lead_time_days", "Срок поставки, дн.", ("срок поставки",), parse="int", example="10"),
                Col("terms", "Условия", ("условия оплаты",), example="50% предоплата"),
            ],
            _supplier_dup,
            _supplier_create,
        ),
        Kind(
            "product-types",
            "Типы панелей",
            "Продукция для заказов и сделок: толщины, размеры и цены за м² по толщинам.",
            [
                Col("name", "Название", ("наименование", "тип панели"), True, example="Панель FRP 1,5 мм + XPS"),
                Col("technology", "Технология", example="Стеклопластик + XPS"),
                Col("thicknesses", "Толщины, мм", ("толщины", "толщина"), example="20, 30, 50, 100, 150"),
                Col(
                    "thickness_prices",
                    "Цены по толщинам, ₽/м²",
                    ("цены по толщинам", "цены"),
                    example="20: 5500; 30: 6500; 50: 7500",
                    hint="толщина: цена через точку с запятой",
                ),
                Col("base_price", "Базовая цена, ₽/м²", ("базовая цена", "цена"), parse="decimal", example="5500"),
                Col("min_length_mm", "Мин. длина, мм", parse="int", example="2000"),
                Col("max_length_mm", "Макс. длина, мм", parse="int", example="6000"),
                Col("min_width_mm", "Мин. ширина, мм", parse="int", example="2000"),
                Col("max_width_mm", "Макс. ширина, мм", parse="int", example="2200"),
            ],
            _ptype_dup,
            _ptype_create,
            _ptype_validate,
        ),
        Kind(
            "materials",
            "Материалы и остатки",
            "Начальный остаток проводится складской операцией «Инвентаризация».",
            [
                Col("sku", "Артикул", ("код",), True, example="FRP-12"),
                Col("name", "Название", ("наименование",), True, example="Лист FRP 1,2 мм"),
                Col(
                    "kind",
                    "Тип",
                    parse="choice",
                    choices=MATERIAL_KINDS,
                    example="FRP-лист",
                    hint="FRP-лист, ЭППС, Клей, Закладные, Упаковка, Прочее",
                ),
                Col(
                    "unit",
                    "Единица",
                    ("ед.", "ед. изм."),
                    parse="choice",
                    choices=UNITS,
                    example="м²",
                    hint="м², кг, шт, м, л",
                ),
                Col("price", "Учётная цена, ₽", ("цена",), parse="decimal", example="290"),
                Col("opening_stock", "Начальный остаток", ("остаток",), parse="decimal", example="1200"),
                Col("min_stock", "Минимальный запас", ("мин. запас",), parse="decimal", example="500"),
                Col("target_stock", "Целевой запас", parse="decimal", example="2500"),
                Col("lead_time_days", "Срок поставки, дн.", ("срок поставки",), parse="int", example="10"),
                Col("pack_size", "Кратность заказа", ("кратность",), parse="decimal", example="100"),
                Col("supplier", "Поставщик", example="ООО «КомпозитСнаб»"),
            ],
            _material_dup,
            _material_create,
            _material_validate,
        ),
        Kind(
            "customers",
            "Клиенты",
            "Дубли ищутся по ИНН и названию.",
            [
                Col(
                    "name",
                    "Название / ФИО",
                    ("название", "клиент", "наименование", "фио"),
                    True,
                    example="ООО «СтройМонтаж»",
                ),
                Col(
                    "kind",
                    "Тип",
                    parse="choice",
                    choices={
                        "юрлицо": "company",
                        "юр. лицо": "company",
                        "компания": "company",
                        "физлицо": "person",
                        "физ. лицо": "person",
                        "частное лицо": "person",
                    },
                    example="юрлицо",
                    hint="юрлицо или физлицо",
                ),
                Col("inn", "ИНН", example="7702345678"),
                Col("phone", "Телефон", example="+7 900 111-22-33"),
                Col("email", "Email", ("почта", "e-mail"), example="info@example.ru"),
                Col("source", "Источник", example="Рекомендация"),
                Col("manager", "Менеджер (логин)", ("менеджер",), example="sales"),
                Col("notes", "Примечание", ("комментарий",), example=""),
            ],
            _customer_dup,
            _customer_create,
            _customer_validate,
        ),
        Kind(
            "accounts",
            "Денежные счета",
            "Остаток на дату начала работы в системе.",
            [
                Col("name", "Название", ("счёт", "счет"), True, example="Расчётный счёт"),
                Col(
                    "kind",
                    "Тип",
                    parse="choice",
                    choices={"банк": "bank", "расчётный": "bank", "касса": "cash", "наличные": "cash"},
                    example="банк",
                    hint="банк или касса",
                ),
                Col("opening_balance", "Остаток, ₽", ("остаток",), True, parse="decimal", example="1500000"),
                Col("opening_date", "Дата остатка", ("дата",), True, parse="date", example="01.01.2027"),
            ],
            _account_dup,
            _account_create,
        ),
        Kind(
            "planned",
            "Открытые долги и плановые платежи",
            "Долги клиентов и поставщикам, налоги, аренда. Попадают в платёжный календарь и прогноз кассы.",
            [
                Col("date", "Дата", ("плановая дата", "срок"), True, parse="date", example="15.01.2027"),
                Col(
                    "direction",
                    "Направление",
                    ("тип",),
                    True,
                    parse="choice",
                    choices={
                        "поступление": "in",
                        "приход": "in",
                        "нам должны": "in",
                        "выплата": "out",
                        "расход": "out",
                        "мы должны": "out",
                    },
                    example="выплата",
                    hint="поступление или выплата",
                ),
                Col("amount", "Сумма, ₽", ("сумма",), True, parse="decimal", example="180000"),
                Col("counterparty", "Контрагент", example="ИП Арендодатель"),
                Col("category", "Статья", example="Аренда"),
                Col("mandatory", "Обязательный", parse="bool", example="да"),
                Col("confirmed", "Подтверждён", parse="bool", example="да", hint="нет — «вероятный» платёж"),
                Col("comment", "Комментарий", ("назначение",), example="Аренда за январь"),
            ],
            _planned_dup,
            _planned_create,
            _planned_validate,
        ),
    ]
}


def get_kind(code: str) -> Kind:
    if code not in KINDS:
        raise BusinessRuleError("Неизвестный вид данных.", code="not_found")
    return KINDS[code]


def describe() -> list[dict]:
    return [
        {
            "code": k.code,
            "title": k.title,
            "description": k.description,
            "columns": [
                {"title": c.title, "required": c.required, "hint": c.hint, "example": c.example} for c in k.cols
            ],
        }
        for k in KINDS.values()
    ]


def template(code: str) -> bytes:
    import io

    from openpyxl import Workbook
    from openpyxl.styles import Font

    k = get_kind(code)
    wb = Workbook()
    ws = wb.active
    ws.title = k.title[:31]
    ws.append([c.title + (" *" if c.required else "") for c in k.cols])
    ws.append([c.example for c in k.cols])
    for i, c in enumerate(k.cols, start=1):
        ws.cell(row=1, column=i).font = Font(bold=True)
        ws.column_dimensions[ws.cell(row=1, column=i).column_letter].width = max(14, len(c.title) + 4)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def preview(org, code: str, filename: str, content: bytes) -> dict:
    """Проверяет файл: каждая строка получает статус ok / duplicate / error. Ничего не сохраняет."""
    k = get_kind(code)
    rows = [r for r in _parse_rows(filename, content) if any(str(c).strip() for c in r if c is not None)]
    if not rows:
        raise BusinessRuleError("Файл пустой.")
    if len(rows) > MAX_ROWS + 1:
        raise BusinessRuleError(f"Слишком много строк: больше {MAX_ROWS}. Разделите файл.")
    head = [str(c).strip().rstrip("*").strip().lower() for c in rows[0]]
    idx = {}
    for c in k.cols:
        for i, h in enumerate(head):
            if h in c.names():
                idx[c.key] = i
                break
    missing = [c.title for c in k.cols if c.required and c.key not in idx]
    if missing:
        raise BusinessRuleError(
            "В первой строке нет обязательных колонок: " + ", ".join(missing) + ". Скачайте шаблон."
        )
    seen: set = set()
    out = []
    for n, r in enumerate(rows[1:], start=2):
        data, shown, errors = {}, {}, []
        for c in k.cols:
            i = idx.get(c.key)
            raw = r[i] if i is not None and i < len(r) else None
            shown[c.key] = str(raw).strip() if raw not in (None, "") else None
            try:
                data[c.key] = _parse(c, raw)
            except ValueError as e:
                errors.append(f"{c.title}: {e}")
                data[c.key] = None
            if c.required and data[c.key] is None and not any(e.startswith(c.title) for e in errors):
                errors.append(f"{c.title}: обязательно")
        if not errors and k.validate:
            errors += k.validate(org, data)
        reason = None if errors else k.duplicate(org, data, seen)
        status = "error" if errors else ("duplicate" if reason else "ok")
        out.append(
            {
                "line": n,
                "status": status,
                "errors": errors + ([reason] if reason else []),
                "data": shown,
                "_data": data,
            }
        )
    return {
        "kind": code,
        "columns": [{"key": c.key, "title": c.title} for c in k.cols],
        "rows": out,
        "ok": sum(1 for r in out if r["status"] == "ok"),
        "duplicates": sum(1 for r in out if r["status"] == "duplicate"),
        "errors": sum(1 for r in out if r["status"] == "error"),
    }


def public(result: dict) -> dict:
    return {**result, "rows": [{kk: v for kk, v in r.items() if kk != "_data"} for r in result["rows"]]}


@transaction.atomic
def confirm(org, user, code: str, filename: str, content: bytes) -> dict:
    """Повторно проверяет файл и сохраняет корректные строки; дубли и ошибки пропускаются."""
    k = get_kind(code)
    result = preview(org, code, filename, content)
    created = 0
    for r in result["rows"]:
        if r["status"] == "ok":
            k.create(org, user, r["_data"])
            created += 1
    return {"created": created, "skipped_duplicates": result["duplicates"], "skipped_errors": result["errors"]}
