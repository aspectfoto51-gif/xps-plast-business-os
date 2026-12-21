import hashlib
import html
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from apps.core.exceptions import BusinessRuleError

from .models import Invitation, User

logger = logging.getLogger(__name__)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_invitation(by: User, *, first_name, last_name="", email="", position="", department=None, roles=()):
    token = secrets.token_urlsafe(32)
    inv = Invitation.objects.create(
        organization=by.organization,
        first_name=first_name,
        last_name=last_name,
        email=email,
        position=position,
        department=department,
        token_hash=hash_token(token),
        created_by=by,
        expires_at=timezone.now() + timedelta(hours=settings.INVITATION_TTL_HOURS),
    )
    inv.roles.set(roles)
    link = f"{settings.APP_BASE_URL}/invite/{token}"
    if email:
        send_mail(
            "Приглашение в XPS-PLAST",
            f"{first_name}, вас пригласили в систему управления заводом XPS-PLAST.\n"
            f"Перейдите по ссылке, чтобы задать логин и пароль: {link}\n"
            f"Ссылка действует {settings.INVITATION_TTL_HOURS} ч.",
            None,
            [email],
            fail_silently=True,
        )
    return inv, link


def get_active_invitation(token: str) -> Invitation:
    inv = Invitation.objects.filter(token_hash=hash_token(token)).select_related("organization").first()
    if inv is None or not inv.is_active:
        raise BusinessRuleError("Приглашение недействительно или истекло. Попросите новое.", code="invitation_invalid")
    return inv


@transaction.atomic
def accept_invitation(token: str, username: str, password: str) -> User:
    from django.contrib.auth.password_validation import validate_password
    from django.core.exceptions import ValidationError

    inv = get_active_invitation(token)
    if User.objects.filter(username__iexact=username).exists():
        raise BusinessRuleError("Такой логин уже занят.", field_errors={"username": ["Логин занят."]})
    user = User(
        username=username,
        first_name=inv.first_name,
        last_name=inv.last_name,
        email=inv.email,
        position=inv.position,
        department=inv.department,
        organization=inv.organization,
    )
    try:
        validate_password(password, user)
    except ValidationError as e:
        raise BusinessRuleError("Пароль слишком простой.", field_errors={"password": e.messages}) from e
    user.set_password(password)
    user.save()
    user.roles.set(inv.roles.all())
    inv.accepted_at = timezone.now()
    inv.accepted_user = user
    inv.save(update_fields=["accepted_at", "accepted_user"])
    return user


def revoke_sessions(user: User):
    for s in Session.objects.filter(expire_date__gt=timezone.now()).iterator():
        if s.get_decoded().get("_auth_user_id") == str(user.pk):
            s.delete()


def active_work(user: User) -> dict:
    from apps.tasks.models import Task

    tasks = Task.objects.filter(assignee=user, archived_at__isnull=True).exclude(
        status__in=[Task.Status.DONE, Task.Status.CANCELLED]
    )
    result = {"tasks": [{"id": str(t.pk), "number": t.number, "title": t.title} for t in tasks]}
    for hook in ACTIVE_WORK_HOOKS:
        result.update(hook(user))
    return result


# Модули этапа 2 добавляют сюда свои активные сущности (заказы, задания) и переназначение.
ACTIVE_WORK_HOOKS: list = []
REASSIGN_HOOKS: list = []


@transaction.atomic
def deactivate(user: User, by: User, reassign_to: User | None, request=None):
    from apps.audit.services import record, snapshot
    from apps.tasks.models import Task

    if user.pk == by.pk:
        raise BusinessRuleError("Нельзя деактивировать самого себя.")
    if reassign_to is not None:
        if reassign_to.organization_id != user.organization_id or not reassign_to.is_active:
            raise BusinessRuleError("Сотрудник для передачи не найден.")
        for task in (
            Task.objects.select_for_update()
            .filter(assignee=user, archived_at__isnull=True)
            .exclude(status__in=[Task.Status.DONE, Task.Status.CANCELLED])
        ):
            before = snapshot(task)
            task.assignee = reassign_to
            task.version += 1
            task.save(update_fields=["assignee", "version", "updated_at"])
            record(
                request,
                task,
                "reassign",
                before=before,
                after=snapshot(task),
                reason=f"Передача дел при деактивации {user.display_name}",
            )
        for hook in REASSIGN_HOOKS:
            hook(user, reassign_to, request)
    elif active_work(user)["tasks"]:
        raise BusinessRuleError(
            "У сотрудника есть активные задачи. Выберите, кому их передать.", code="reassign_required"
        )
    user.is_active = False
    user.deactivated_at = timezone.now()
    user.save(update_fields=["is_active", "deactivated_at"])
    revoke_sessions(user)


# ---------- Восстановление пароля ----------

# Повторная ссылка тому же сотруднику — не чаще, чем раз в RESET_COOLDOWN секунд.
RESET_COOLDOWN = 120


def password_reset_link(user: User) -> str:
    """Одноразовая ссылка: перестаёт работать после смены пароля или входа, срок — PASSWORD_RESET_TIMEOUT."""
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    return f"{settings.APP_BASE_URL}/reset-password/{uid}/{token}"


def find_user_for_reset(login: str) -> User | None:
    """Ищет действующего сотрудника по логину или почте. Почта должна быть уникальной."""
    login = (login or "").strip()
    if not login:
        return None
    qs = User.objects.filter(is_active=True, deactivated_at__isnull=True)
    user = qs.filter(username__iexact=login).first()
    if user is None and "@" in login:
        found = list(qs.filter(email__iexact=login)[:2])
        user = found[0] if len(found) == 1 else None
    return user


def recovery_channels(user: User) -> list[str]:
    """Куда реально уйдёт ссылка: почта (если указана) и Telegram (если привязан и бот настроен)."""
    channels = []
    if user.email:
        channels.append("email")
    if user.telegram_chat_id and settings.TELEGRAM_BOT_TOKEN:
        channels.append("telegram")
    return channels


def request_password_reset(login: str) -> None:
    """«Забыл пароль». Ответ пользователю всегда одинаковый, чтобы по нему нельзя было узнать,
    есть ли такой логин. Сама отправка идёт в фоне (Celery), чтобы не выдавать это и по времени ответа."""
    user = find_user_for_reset(login)
    if user is None:
        logger.info("password reset: login not found")
        return
    if not recovery_channels(user):
        logger.warning("password reset: user %s has no email or Telegram", user.username)
        return
    if not cache.add(f"pwreset:{user.pk}", 1, RESET_COOLDOWN):
        return
    from .tasks import send_password_reset

    uid = str(user.pk)
    transaction.on_commit(lambda: send_password_reset.delay(uid))


def deliver_password_reset(user: User) -> list[str]:
    """Отправляет ссылку по всем доступным каналам. Возвращает каналы, куда ушло."""
    from apps.notifications.telegram import NotConfigured, SendError, send_message

    link = password_reset_link(user)
    hours = max(1, settings.PASSWORD_RESET_TIMEOUT // 3600)
    text = (
        f"{user.first_name or user.username}, кто-то (возможно, вы) запросил смену пароля в XPS-PLAST.\n"
        f"Чтобы задать новый пароль, откройте ссылку: {link}\n"
        f"Ссылка одноразовая и действует {hours} ч.\n"
        "Если вы ничего не запрашивали — просто проигнорируйте это сообщение, пароль останется прежним."
    )
    sent = []
    if user.email:
        try:
            send_mail("Смена пароля в XPS-PLAST", text, None, [user.email])
            sent.append("email")
        except Exception:  # почтовый сервер недоступен — пробуем Telegram
            logger.exception("password reset: email to %s failed", user.username)
    if user.telegram_chat_id:
        try:
            send_message(user.telegram_chat_id, html.escape(text))
            sent.append("telegram")
        except (NotConfigured, SendError):
            logger.exception("password reset: telegram to %s failed", user.username)
    logger.info("password reset: link for %s sent via %s", user.username, ",".join(sent) or "nothing")
    return sent
