from decimal import Decimal

from django.db import models

from apps.core.models import OrgModel


class Unit(models.TextChoices):
    M2 = "m2", "м²"
    KG = "kg", "кг"
    PCS = "pcs", "шт"
    M = "m", "м"
    L = "l", "л"


class ProductType(OrgModel):
    """Тип панели с допустимыми габаритами (справочник для проверки заказа)."""

    name = models.CharField("Название", max_length=200)
    technology = models.CharField("Технология", max_length=100, blank=True)
    min_length_mm = models.PositiveIntegerField("Мин. длина, мм", default=500)
    max_length_mm = models.PositiveIntegerField("Макс. длина, мм", default=6000)
    min_width_mm = models.PositiveIntegerField("Мин. ширина, мм", default=300)
    max_width_mm = models.PositiveIntegerField("Макс. ширина, мм", default=1250)
    thicknesses_mm = models.JSONField("Допустимые толщины, мм", default=list, blank=True)
    base_price = models.DecimalField("Базовая цена за м², ₽", max_digits=18, decimal_places=2, null=True, blank=True)
    thickness_prices = models.JSONField(
        "Цены за м² по толщинам, ₽", default=dict, blank=True, help_text='{"50": "7500.00"}; нет толщины — базовая'
    )

    class Meta:
        verbose_name = "Тип панели"
        verbose_name_plural = "Типы панелей"

    def __str__(self) -> str:
        return self.name

    def price_for(self, thickness_mm: int | None):
        """Цена за м² для толщины: из таблицы цен, иначе базовая."""
        v = self.thickness_prices.get(str(thickness_mm)) if thickness_mm else None
        return Decimal(str(v)) if v not in (None, "") else self.base_price

    def check_dimensions(self, length_mm: int, width_mm: int, thickness_mm: int | None) -> list[str]:
        problems = []
        if not (self.min_length_mm <= length_mm <= self.max_length_mm):
            problems.append(f"Длина {length_mm} мм вне диапазона {self.min_length_mm}–{self.max_length_mm} мм")
        if not (self.min_width_mm <= width_mm <= self.max_width_mm):
            problems.append(f"Ширина {width_mm} мм вне диапазона {self.min_width_mm}–{self.max_width_mm} мм")
        if thickness_mm and self.thicknesses_mm and thickness_mm not in self.thicknesses_mm:
            problems.append(f"Толщина {thickness_mm} мм не входит в {self.thicknesses_mm}")
        return problems


class Material(OrgModel):
    class Kind(models.TextChoices):
        FRP = "frp", "FRP-лист"
        XPS = "xps", "ЭППС"
        GLUE = "glue", "Клей"
        INSERT = "insert", "Закладные"
        PACKAGING = "packaging", "Упаковка"
        OTHER = "other", "Прочее"

    sku = models.CharField("Артикул", max_length=50)
    name = models.CharField("Название", max_length=200)
    kind = models.CharField("Тип", max_length=20, choices=Kind.choices, default=Kind.OTHER)
    unit = models.CharField("Единица", max_length=5, choices=Unit.choices, default=Unit.PCS)
    price = models.DecimalField("Учётная цена за ед., ₽", max_digits=18, decimal_places=2, null=True, blank=True)
    supplier = models.ForeignKey(
        "procurement.Supplier", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    min_stock = models.DecimalField("Минимальный запас", max_digits=18, decimal_places=4, default=0)
    target_stock = models.DecimalField("Целевой запас", max_digits=18, decimal_places=4, default=0)
    lead_time_days = models.PositiveIntegerField("Срок поставки, дн.", default=7)
    safety_days = models.PositiveIntegerField("Страховой буфер, дн.", default=2)
    pack_size = models.DecimalField("Кратность заказа", max_digits=18, decimal_places=4, default=1)

    class Meta:
        verbose_name = "Материал"
        verbose_name_plural = "Материалы"
        constraints = [models.UniqueConstraint(fields=["organization", "sku"], name="uniq_material_sku")]

    def __str__(self) -> str:
        return f"{self.name} ({self.get_unit_display()})"


class BomVersion(OrgModel):
    """Рецептура (BOM) типа панели. Нормы утверждает производство."""

    product_type = models.ForeignKey(ProductType, on_delete=models.PROTECT, related_name="boms")
    number = models.PositiveIntegerField(default=1)
    thickness_mm = models.PositiveIntegerField("Толщина, мм (пусто — для всех)", null=True, blank=True)
    valid_from = models.DateField("Действует с")
    approved = models.BooleanField("Утверждена производством", default=False)
    comment = models.TextField(blank=True)

    class Meta:
        verbose_name = "Рецептура"
        verbose_name_plural = "Рецептуры"
        ordering = ["-valid_from", "-number"]

    def __str__(self) -> str:
        t = f", {self.thickness_mm} мм" if self.thickness_mm else ""
        return f"{self.product_type} v{self.number}{t}"


class BomItem(models.Model):
    class Basis(models.TextChoices):
        PER_M2 = "per_m2", "на м² панели"
        PER_PANEL = "per_panel", "на панель"

    bom = models.ForeignKey(BomVersion, on_delete=models.CASCADE, related_name="items")
    material = models.ForeignKey(Material, on_delete=models.PROTECT, related_name="+")
    basis = models.CharField(max_length=10, choices=Basis.choices, default=Basis.PER_M2)
    quantity = models.DecimalField("Норма", max_digits=18, decimal_places=6)
    surfaces = models.PositiveSmallIntegerField("Количество поверхностей", default=1)
    waste_pct = models.DecimalField("Отходы, %", max_digits=6, decimal_places=2, default=0)

    class Meta:
        verbose_name = "Позиция рецептуры"
        verbose_name_plural = "Позиции рецептуры"
