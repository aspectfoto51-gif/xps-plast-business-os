"""Перенос данных из файла CSV/XLSX без интерфейса: python manage.py import_data materials остатки.xlsx --user evgeny"""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.core.exceptions import BusinessRuleError
from apps.dataimport import services
from apps.identity.models import User


class Command(BaseCommand):
    help = "Импорт справочников и остатков: " + ", ".join(services.KINDS)

    def add_arguments(self, parser):
        parser.add_argument("kind", choices=list(services.KINDS))
        parser.add_argument("file")
        parser.add_argument("--user", required=True, help="логин собственника, от имени которого импорт")
        parser.add_argument("--dry-run", action="store_true", help="только проверить файл")

    def handle(self, kind, file, user, dry_run, **opts):
        u = User.objects.filter(username=user, is_active=True).first()
        if not u or not u.organization_id:
            raise CommandError(f"Пользователь {user} не найден")
        path = Path(file)
        try:
            res = services.preview(u.organization, kind, path.name, path.read_bytes())
        except BusinessRuleError as e:
            raise CommandError(str(e)) from e
        for r in res["rows"]:
            if r["status"] != "ok":
                self.stdout.write(f"строка {r['line']}: {r['status']} — {'; '.join(r['errors'])}")
        self.stdout.write(f"Готово к загрузке: {res['ok']}, дублей: {res['duplicates']}, ошибок: {res['errors']}")
        if dry_run:
            return
        out = services.confirm(u.organization, u, kind, path.name, path.read_bytes())
        self.stdout.write(self.style.SUCCESS(f"Загружено: {out['created']}"))
