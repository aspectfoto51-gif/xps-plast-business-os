"""Проверка стенда после восстановления из резервной копии (AC-08).

Запуск на восстановленной базе: python manage.py check_restore
Код выхода 1, если есть критические ошибки.
"""

from django.core.management.base import BaseCommand
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.models import Max, Q
from django.test import Client
from django.utils import timezone

OK, WARN, FAIL = "OK", "ВНИМАНИЕ", "ОШИБКА"


class Command(BaseCommand):
    help = "Проверяет восстановленную базу: миграции, данные, права, склад, финансы, outbox"

    def handle(self, *args, **kw):
        import logging

        from django.test import override_settings

        logging.getLogger("django.request").setLevel(logging.ERROR)
        # MFA проверяется отдельно; здесь нужен доступ к API от имени пользователя без входа по коду
        with override_settings(MFA_REQUIRED_FOR_OWNERS=False):
            return self._run(**kw)

    def _run(self, **opts):
        from django.conf import settings

        from apps.audit.models import AuditEvent
        from apps.catalog.models import Material
        from apps.core.models import OutboxEvent
        from apps.finance import services as fin
        from apps.finance.models import Account, Transaction
        from apps.identity.models import Organization, User
        from apps.identity.permissions_registry import ALL, PERMISSIONS
        from apps.inventory.services import on_hand
        from apps.production.models import ProductionJob
        from apps.sales.models import Order
        from apps.tasks.models import Task

        results = []

        def add(level, name, detail=""):
            results.append((level, name, detail))

        # 1. Схема
        plan = MigrationExecutor(connection).migration_plan(MigrationExecutor(connection).loader.graph.leaf_nodes())
        add(
            OK if not plan else FAIL,
            "Миграции применены",
            "" if not plan else f"не применено: {len(plan)} — выполните migrate",
        )

        # 2. Объём данных и свежесть копии (RPO)
        counts = {
            "организаций": Organization.objects.count(),
            "пользователей": User.objects.count(),
            "задач": Task.objects.count(),
            "заказов": Order.objects.count(),
            "заданий": ProductionJob.objects.count(),
            "операций ДДС": Transaction.objects.count(),
        }
        add(
            OK if counts["организаций"] and counts["пользователей"] else FAIL,
            "Данные на месте",
            ", ".join(f"{k}: {v}" for k, v in counts.items()),
        )
        last = AuditEvent.objects.aggregate(m=Max("created_at"))["m"]
        if last:
            hours = (timezone.now() - last).total_seconds() / 3600
            add(
                OK if hours <= 24 else WARN,
                "Последнее изменение в копии",
                f"{timezone.localtime(last):%d.%m.%Y %H:%M} ({hours:.0f} ч назад; цель RPO ≤ 24 ч)",
            )

        # 3. Пользователи и права
        unknown = set()
        for codes in User.objects.filter(is_active=True).values_list("roles__permissions", flat=True):
            for c in codes or []:
                if c != ALL and c not in PERMISSIONS:
                    unknown.add(c)
        add(OK if not unknown else WARN, "Коды прав в ролях известны", ", ".join(sorted(unknown)))
        owners = [u for u in User.objects.filter(is_active=True) if u.is_owner]
        no_mfa = [u.username for u in owners if not u.mfa_enabled]
        add(OK if owners else FAIL, "Есть активный собственник", ", ".join(u.username for u in owners))
        add(OK if not no_mfa else WARN, "MFA у собственников", ("без MFA: " + ", ".join(no_mfa)) if no_mfa else "")

        host = (settings.ALLOWED_HOSTS or ["localhost"])[0].lstrip(".")
        if host == "*":
            host = "localhost"
        client = Client(HTTP_HOST=host, secure=not settings.DEBUG)
        limited = next((u for u in User.objects.filter(is_active=True) if not u.has_code("strategy.view")), None)
        if limited:
            client.force_login(limited)
            code = client.get("/api/v1/goals/").status_code
            add(
                OK if code == 403 else FAIL,
                "Запрет доступа к стратегии без права",
                f"{limited.username}: ответ {code}, ожидается 403",
            )
            fin_code = client.get("/api/v1/finance/summary/").status_code
            if not limited.has_code("finance.view"):
                add(
                    OK if fin_code == 403 else FAIL,
                    "Запрет доступа к финансам без права",
                    f"{limited.username}: ответ {fin_code}",
                )
            client.logout()
        else:
            add(WARN, "Запрет доступа без права", "нет сотрудника без доступа к стратегии — проверка пропущена")
        if owners:
            client.force_login(owners[0])
            bad = [
                p
                for p in ("/api/v1/dashboard/", "/api/v1/tasks/", "/api/v1/orders/", "/api/v1/finance/summary/")
                if client.get(p).status_code != 200
            ]
            add(OK if not bad else FAIL, "Основные разделы открываются у собственника", ", ".join(bad))
            client.logout()
        if Organization.objects.count() > 1:
            leak = Task.objects.exclude(organization_id__in=Organization.objects.values("pk")).count()
            add(OK if not leak else FAIL, "Нет данных без организации", f"{leak}")

        # 4. Склад: остатки неотрицательны
        negative = [m.sku for m in Material.objects.filter(archived_at__isnull=True) if on_hand(m.pk) < 0]
        add(OK if not negative else WARN, "Остатки склада неотрицательны", ", ".join(negative[:20]))

        # 5. Финансы: остатки считаются, перемещения парные
        try:
            total = sum((fin.account_balance(a) for a in Account.objects.filter(archived_at__isnull=True)), 0)
            add(OK, "Остатки на счетах рассчитываются", f"итого {total:,.2f} ₽".replace(",", " "))
        except Exception as e:  # noqa: BLE001
            add(FAIL, "Остатки на счетах рассчитываются", str(e))
        broken = Transaction.objects.filter(
            Q(transfer_pair__isnull=False) & Q(transfer_pair__transfer_pair__isnull=True)
        )
        add(OK if not broken.exists() else FAIL, "Перемещения между счетами парные", f"{broken.count()}")

        # 6. Outbox: необработанные события будут обработаны worker'ом
        pending = OutboxEvent.objects.filter(processed_at__isnull=True)
        failed = pending.filter(attempts__gte=10).count()
        add(
            OK if not failed else WARN,
            "Очередь событий (outbox)",
            f"ожидают: {pending.count()}, с ошибкой: {failed}; после запуска worker очередь обработается",
        )

        width = max(len(n) for _, n, _ in results)
        for level, name, detail in results:
            style = {OK: self.style.SUCCESS, WARN: self.style.WARNING, FAIL: self.style.ERROR}[level]
            self.stdout.write(f"{style(f'[{level}]'):<20} {name:<{width}}  {detail}")
        fails = sum(1 for r in results if r[0] == FAIL)
        self.stdout.write("")
        if fails:
            self.stdout.write(self.style.ERROR(f"Критических ошибок: {fails}. Стенд не готов."))
            raise SystemExit(1)
        self.stdout.write(self.style.SUCCESS("Восстановление проверено: критических ошибок нет."))
