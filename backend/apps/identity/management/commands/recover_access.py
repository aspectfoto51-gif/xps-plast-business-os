"""Аварийное восстановление доступа с сервера, когда «Забыл пароль» не помогает
(нет ни почты, ни Telegram, или потерян телефон с кодами двухфакторного входа).

    python manage.py recover_access evgeny               # ссылка для смены пароля
    python manage.py recover_access evgeny --reset-mfa   # плюс сброс двухфакторного входа
"""

from django.core.management.base import BaseCommand, CommandError

from apps.identity.models import User
from apps.identity.services import password_reset_link


class Command(BaseCommand):
    help = "Выдаёт одноразовую ссылку для смены пароля; с --reset-mfa сбрасывает двухфакторный вход"

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("--reset-mfa", action="store_true", help="сбросить двухфакторный вход")

    def handle(self, *args, username, reset_mfa, **opts):
        user = User.objects.filter(username__iexact=username, is_active=True).first()
        if user is None:
            raise CommandError(f"Действующий сотрудник с логином «{username}» не найден.")
        if reset_mfa:
            user.mfa_enabled, user.totp_secret = False, ""
            user.save(update_fields=["mfa_enabled", "totp_secret"])
            self.stdout.write("Двухфакторный вход сброшен. При следующем входе его нужно будет настроить заново.")
        self.stdout.write(f"Ссылка для смены пароля (одноразовая):\n{password_reset_link(user)}")
