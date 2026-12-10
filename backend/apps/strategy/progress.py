"""Формулы прогресса (раздел 04 ТЗ). Неизвестное значение не считается нулём."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal


@dataclass(frozen=True)
class Progress:
    status: str  # ok | no_data | achieved | not_achieved
    percent: Decimal | None  # может превышать 100
    bar: Decimal | None  # 0..100 для полосы
    formula: str


def _q(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def kpi_progress(base: Decimal | None, target: Decimal | None, fact: Decimal | None, direction: str) -> Progress:
    if target is None or fact is None:
        return Progress("no_data", None, None, "нет целевого или фактического значения")

    if direction == "decrease":
        if base is None:
            status = "achieved" if fact <= target else "not_achieved"
            return Progress(status, None, None, "факт ≤ цель (база не задана)")
        denom = base - target
        if denom <= 0:
            status = "achieved" if fact <= target else "not_achieved"
            return Progress(status, None, None, "нулевой знаменатель: показан статус достижения")
        pct = (base - fact) / denom * 100
        formula = "(база − факт) / (база − цель) × 100%"
    else:
        b = base if base is not None else Decimal(0)
        denom = target - b
        if denom <= 0:
            status = "achieved" if fact >= target else "not_achieved"
            return Progress(status, None, None, "нулевой знаменатель: показан статус достижения")
        pct = (fact - b) / denom * 100
        formula = "(факт − база) / (цель − база) × 100%" if base is not None else "факт / цель × 100%"

    pct = _q(pct)
    bar = min(max(pct, Decimal(0)), Decimal(100))
    return Progress("ok", pct, bar, formula)


def task_progress(tasks: list[tuple[Decimal, bool]]) -> Decimal | None:
    """Сумма весов завершённых задач / сумма весов. tasks = [(вес, завершена)]."""
    total = sum((w for w, _ in tasks), Decimal(0))
    if total == 0:
        return None
    done = sum((w for w, d in tasks if d), Decimal(0))
    return _q(done / total * 100)
