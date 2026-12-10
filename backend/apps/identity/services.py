import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.sessions.models import Session
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from apps.core.exceptions import BusinessRuleError

from .models import Invitation, User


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
