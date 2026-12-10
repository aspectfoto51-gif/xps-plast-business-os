"""Расчёт потребности в материалах по рецептуре (раздел 08 ТЗ)."""

from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from .models import BomItem, BomVersion


def active_bom(product_type, thickness_mm: int | None, on: date) -> BomVersion | None:
    qs = BomVersion.objects.filter(
        product_type=product_type, valid_from__lte=on, archived_at__isnull=True, approved=True
    )
    return (qs.filter(thickness_mm=thickness_mm).first() if thickness_mm else None) or qs.filter(
        thickness_mm__isnull=True
    ).first()


def item_requirement(item: BomItem, area_m2: Decimal, panels: Decimal) -> Decimal:
    """Например FRP на две стороны = 2 × площадь × (1 + отходы); клей = площадь × норма × поверхности."""
    base = area_m2 if item.basis == BomItem.Basis.PER_M2 else panels
    qty = base * item.quantity * item.surfaces * (1 + item.waste_pct / 100)
    return qty.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def requirements_for_lines(lines, on: date) -> tuple[dict, list[str]]:
    """lines: [(product_type, thickness_mm, area_m2, panels)] → ({material_id: qty}, [предупреждения])."""
    totals: dict = defaultdict(Decimal)
    warnings = []
    for product_type, thickness, area, panels in lines:
        bom = active_bom(product_type, thickness, on)
        if bom is None:
            warnings.append(f"Нет утверждённой рецептуры для «{product_type}» {thickness or ''} мм")
            continue
        for item in bom.items.select_related("material"):
            totals[item.material_id] += item_requirement(item, area, panels)
    return dict(totals), warnings
