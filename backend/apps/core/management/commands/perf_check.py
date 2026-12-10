"""Замер времени ответа основных экранов (AC-08, тест производительности).

python manage.py perf_check --user evgeny --repeat 20 --max-p95 800
"""

import statistics
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.test import Client

ENDPOINTS = [
    ("Главная", "/api/v1/dashboard/"),
    ("Задачи", "/api/v1/tasks/"),
    ("Цели", "/api/v1/goals/"),
    ("Заказы", "/api/v1/orders/"),
    ("Панель продаж", "/api/v1/sales/dashboard/"),
    ("Задания цеха", "/api/v1/production-jobs/"),
    ("Загрузка цеха", "/api/v1/production/load/"),
    ("Склад", "/api/v1/stock/balances/"),
    ("Финансы: сводка", "/api/v1/finance/summary/"),
    ("Прогноз кассы 90 дн.", "/api/v1/finance/forecast/?horizon=90"),
    ("P&L", "/api/v1/finance/pnl/"),
    ("Риски", "/api/v1/signals/"),
    ("Недельная сводка", "/api/v1/reports/weekly/"),
]


class Command(BaseCommand):
    help = "Измеряет время ответа API под одним пользователем; падает, если p95 выше порога"

    def add_arguments(self, parser):
        parser.add_argument("--user", required=True, help="логин собственника")
        parser.add_argument("--repeat", type=int, default=20)
        parser.add_argument("--max-p95", type=int, default=1000, help="порог p95, мс")

    def handle(self, *args, **kw):
        import logging

        from django.test import override_settings

        logging.getLogger("django.request").setLevel(logging.ERROR)
        # MFA проверяется отдельно; здесь нужен доступ к API от имени пользователя без входа по коду
        with override_settings(MFA_REQUIRED_FOR_OWNERS=False):
            return self._run(**kw)

    def _run(self, user, repeat, max_p95, **opts):
        from apps.identity.models import User

        u = User.objects.filter(username=user, is_active=True).first()
        if not u:
            raise CommandError(f"Пользователь {user} не найден")
        host = next((h.lstrip(".") for h in settings.ALLOWED_HOSTS if h != "*"), "localhost")
        client = Client(HTTP_HOST=host, secure=not settings.DEBUG)
        client.force_login(u)
        slow = []
        self.stdout.write(f"{'Экран':<24}{'ответ':>7}{'p50, мс':>10}{'p95, мс':>10}")
        for name, url in ENDPOINTS:
            times, code = [], None
            for _ in range(repeat):
                t = time.perf_counter()
                code = client.get(url).status_code
                times.append((time.perf_counter() - t) * 1000)
            times.sort()
            p50 = statistics.median(times)
            p95 = times[max(0, int(round(0.95 * len(times))) - 1)]
            mark = "" if p95 <= max_p95 and code == 200 else "  ← медленно" if code == 200 else "  ← ошибка"
            if mark:
                slow.append(name)
            self.stdout.write(f"{name:<24}{code:>7}{p50:>10.0f}{p95:>10.0f}{mark}")
        if slow:
            raise CommandError(f"Не уложились в {max_p95} мс или ошибка: {', '.join(slow)}")
        self.stdout.write(self.style.SUCCESS(f"Все экраны быстрее {max_p95} мс (p95)."))
