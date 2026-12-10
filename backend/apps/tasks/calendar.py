"""Рабочий календарь: выходные сб/вс плюс исключения из таблицы Holiday."""

from datetime import date, timedelta

from .models import Holiday


class WorkCalendar:
    def __init__(self, organization_id):
        rows = Holiday.objects.filter(organization_id=organization_id).values_list("date", "is_working")
        self.overrides = dict(rows)

    def is_workday(self, d: date) -> bool:
        if d in self.overrides:
            return self.overrides[d]
        return d.weekday() < 5

    def add_workdays(self, d: date, n: int) -> date:
        """Сдвиг на n рабочих дней (n может быть 0 или отрицательным)."""
        step = 1 if n >= 0 else -1
        remaining = abs(n)
        cur = d
        while remaining:
            cur += timedelta(days=step)
            if self.is_workday(cur):
                remaining -= 1
        return cur

    def next_workday(self, d: date) -> date:
        while not self.is_workday(d):
            d += timedelta(days=1)
        return d

    def earliest_start_after(self, predecessor_end: date, lag_days: int) -> date:
        """FS: следующая задача начинается на следующий рабочий день после окончания + лаг."""
        return self.add_workdays(predecessor_end, 1 + lag_days)
