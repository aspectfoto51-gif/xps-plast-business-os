"""Создаёт демо-организацию, роли, пользователей и пример целей/задач из ТЗ (для стенда, не для production)."""

from datetime import date, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.identity.models import Department, Organization, Role, User
from apps.identity.permissions_registry import DEFAULT_ROLES
from apps.strategy.models import Goal, GoalVersion, KpiValue
from apps.tasks.models import Task, TaskDependency

DEMO_PASSWORD = "demo-pass-2026"


class Command(BaseCommand):
    help = "Демо-данные для тестового стенда"

    def add_arguments(self, parser):
        parser.add_argument("--password", default=DEMO_PASSWORD)

    @transaction.atomic
    def handle(self, *args, password, **opts):
        org, _ = Organization.objects.get_or_create(name="XPS-PLAST (демо)")
        roles = {}
        for code, spec in DEFAULT_ROLES.items():
            roles[code], _ = Role.objects.update_or_create(
                organization=org, code=code, defaults={"name": spec["name"], "permissions": spec["permissions"]}
            )
        depts = {
            n: Department.objects.get_or_create(organization=org, name=n)[0]
            for n in ["Руководство", "Продажи", "Производство", "Закупки и склад"]
        }

        def user(username, first, last, position, dept, role_codes, staff=False):
            u, created = User.objects.get_or_create(username=username, defaults={"organization": org})
            u.first_name, u.last_name, u.position, u.department, u.organization = (
                first,
                last,
                position,
                depts[dept],
                org,
            )
            u.is_staff = u.is_superuser = staff
            u.set_password(password)
            u.save()
            u.roles.set([roles[c] for c in role_codes])
            return u

        evgeny = user("evgeny", "Евгений", "", "Собственник: маркетинг и финансы", "Руководство", ["owner"], staff=True)
        partner = user("partner", "Партнёр", "", "Собственник: производство и закупки", "Руководство", ["owner"])
        user("finance", "Ольга", "Счетова", "Финансист", "Руководство", ["finance"])
        manager = user("sales", "Анна", "Продажина", "Менеджер по продажам", "Продажи", ["sales"])
        master = user("master", "Иван", "Цехов", "Мастер цеха", "Производство", ["production"])
        depts["Производство"].head = master
        depts["Производство"].save()

        from ._seed_stage2 import seed as seed_stage2

        if seed_stage2(org, evgeny, manager, master):
            self.stdout.write("Добавлены демо-данные продаж, производства, склада и закупок.")
        from ._seed_stage3 import seed as seed_stage3

        if seed_stage3(org, evgeny, manager, master):
            self.stdout.write("Добавлены демо-данные финансов.")
        if Goal.objects.filter(organization=org).exists():
            self.stdout.write("Демо-данные уже есть, обновлены пользователи и роли.")
            return

        today = date.today()
        g = Goal.objects.create(
            organization=org,
            title="Месячная выручка 1 000 000 ₽ к декабрю 2027",
            owner=evgeny,
            level="year",
            start_date=date(today.year, 1, 1),
            target_date=date(2027, 12, 31),
            status="in_progress",
            kpi_name="Выручка за месяц",
            unit="₽",
            base_value=Decimal("0"),
            target_value=Decimal("1000000"),
            fact_source="Финансы: признанная выручка",
        )
        GoalVersion.objects.create(
            goal=g,
            number=1,
            target_value=g.target_value,
            target_date=g.target_date,
            base_value=g.base_value,
            comment="Исходный план",
            author=evgeny,
        )
        KpiValue.objects.create(
            organization=org,
            goal=g,
            kind="fact",
            period_start=today.replace(day=1),
            period_end=today,
            value=Decimal("320000"),
            source="Ввод вручную",
        )
        subgoals = [
            ("Стабилизировать производство", partner),
            ("Обеспечить достаточный запас сырья", partner),
            ("Создать поток лидов", evgeny),
            ("Сформировать отдел продаж", evgeny),
        ]
        children = [
            Goal.objects.create(
                organization=org,
                parent=g,
                level="quarter",
                title=t,
                owner=o,
                status="in_progress",
                target_date=today + timedelta(days=90),
            )
            for t, o in subgoals
        ]

        n = 0

        def task(title, assignee, end_in, start_in=None, typ="department", goal=None, status="todo", prio="P3"):
            nonlocal n
            n += 1
            return Task.objects.create(
                organization=org,
                number=n,
                title=title,
                initiator=evgeny,
                assignee=assignee,
                type=typ,
                goal=goal,
                status=status,
                priority=prio,
                planned_start=today + timedelta(days=start_in) if start_in is not None else None,
                planned_end=today + timedelta(days=end_in),
            )

        t1 = task("Получить и смонтировать станок", partner, 10, 0, "strategic", children[0], "in_progress", "P1")
        t2 = task("Пусконаладка и пробная партия", master, 17, 11, "department", children[0], prio="P1")
        t3 = task("Замер нормы м² за смену", master, 22, 18, "department", children[0], prio="P2")
        TaskDependency.objects.create(organization=org, predecessor=t1, successor=t2)
        TaskDependency.objects.create(organization=org, predecessor=t2, successor=t3)
        task("Маркетинговый план и бюджет на квартал", evgeny, 5, 0, "strategic", children[2], "in_progress", "P2")
        task("Запустить рекламу в Яндекс Директ", evgeny, 14, 6, "strategic", children[2])
        task("Подготовить шаблон коммерческого предложения", manager, 3, 0, "department", status="in_progress")
        task("Обзвонить базу строительных компаний", manager, 1, 0, "department", prio="P2")
        task("Согласовать поставку FRP-листа", partner, -1, -5, "cross", children[1], prio="P1")
        task("Проверить остатки клея", master, 0, 0, "department")
        task("Личное: встреча с бухгалтером", evgeny, 2, None, "personal")
        from apps.signals.engine import run_rules

        run_rules(org)
        self.stdout.write(
            self.style.SUCCESS(f"Демо готово. Логины: evgeny, partner, sales, master, finance; пароль: {password}")
        )
