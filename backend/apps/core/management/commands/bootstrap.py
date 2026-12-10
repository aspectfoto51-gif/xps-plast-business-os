"""Первый запуск production: организация, роли, отделы, статьи, первый собственник. Без демо-данных.

python manage.py bootstrap --org "ООО «XPS-PLAST»" --username evgeny --first-name Евгений --email owner@example.ru
"""

import secrets

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.finance.services import ensure_categories
from apps.identity.models import Department, Organization, Role, User
from apps.identity.permissions_registry import DEFAULT_ROLES

DEPARTMENTS = ["Руководство", "Продажи", "Производство", "Закупки и склад", "Финансы"]


class Command(BaseCommand):
    help = "Создаёт рабочую организацию и первого собственника (повторный запуск безопасен)"

    def add_arguments(self, parser):
        parser.add_argument("--org", required=True, help="название организации")
        parser.add_argument("--username", required=True)
        parser.add_argument("--first-name", default="")
        parser.add_argument("--last-name", default="")
        parser.add_argument("--email", default="")
        parser.add_argument("--password", default="", help="если не задан — будет сгенерирован и показан один раз")

    @transaction.atomic
    def handle(self, *args, org, username, first_name, last_name, email, password, **opts):
        organization, created = Organization.objects.get_or_create(name=org)
        roles = {}
        for code, spec in DEFAULT_ROLES.items():
            roles[code], _ = Role.objects.get_or_create(
                organization=organization,
                code=code,
                defaults={"name": spec["name"], "permissions": spec["permissions"]},
            )
        for name in DEPARTMENTS:
            Department.objects.get_or_create(organization=organization, name=name)
        ensure_categories(organization)

        user = User.objects.filter(username=username).first()
        if user and user.organization_id != organization.pk:
            raise CommandError(f"Логин {username} уже занят в другой организации")
        shown = ""
        if not user:
            shown = password or secrets.token_urlsafe(12)
            user = User(
                username=username,
                organization=organization,
                email=email,
                first_name=first_name,
                last_name=last_name,
                position="Собственник",
            )
            user.department = Department.objects.get(organization=organization, name="Руководство")
            user.is_staff = user.is_superuser = True
            user.set_password(shown)
            user.save()
        user.roles.add(roles["owner"])

        self.stdout.write(
            self.style.SUCCESS(
                f"Организация «{organization.name}» {'создана' if created else 'уже была'}; собственник: {username}."
            )
        )
        if shown and not password:
            self.stdout.write(f"Временный пароль (показан один раз): {shown}")
        self.stdout.write(
            "При первом входе система попросит подключить приложение-аутентификатор. "
            "Остальных сотрудников приглашайте из раздела «Настройки → Сотрудники»."
        )
