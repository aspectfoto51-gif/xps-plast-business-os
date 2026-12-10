import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models

from .permissions_registry import ALL


class Organization(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField("Название", max_length=200)
    timezone = models.CharField("Часовой пояс", max_length=64, default="Europe/Moscow")
    currency = models.CharField("Валюта", max_length=3, default="RUB")
    workday_end_hour = models.PositiveSmallIntegerField("Конец рабочего дня, час", default=18)
    # Настраиваемые правила: блокировка старта без сырья, обязательный аванс, пороги сигналов
    settings = models.JSONField("Правила", default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Организация"
        verbose_name_plural = "Организации"

    def __str__(self) -> str:
        return self.name

    DEFAULT_RULES = {
        "block_start_on_shortage": True,
        "require_prepayment_to_submit": False,
        "prepayment_min_pct": 0,
        "cash_buffer": 100000,
        "load_warning_pct": 100,
        "kpi_lag_warning_pct": 10,
    }

    def rule(self, key):
        return (self.settings or {}).get(key, self.DEFAULT_RULES.get(key))


class Department(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="departments")
    name = models.CharField("Название", max_length=100)
    head = models.ForeignKey("User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        verbose_name = "Отдел"
        verbose_name_plural = "Отделы"
        constraints = [models.UniqueConstraint(fields=["organization", "name"], name="uniq_department_name")]

    def __str__(self) -> str:
        return self.name


class Role(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="roles")
    code = models.SlugField("Код", max_length=50)
    name = models.CharField("Название", max_length=100)
    permissions = models.JSONField("Разрешения", default=list, blank=True)

    class Meta:
        verbose_name = "Роль"
        verbose_name_plural = "Роли"
        constraints = [models.UniqueConstraint(fields=["organization", "code"], name="uniq_role_code")]

    def __str__(self) -> str:
        return self.name


class User(AbstractUser):
    """Персональная учётная запись. Роли совмещаются; аудит хранит реального автора."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, null=True, on_delete=models.PROTECT, related_name="users")
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL, related_name="users")
    position = models.CharField("Должность", max_length=100, blank=True)
    phone = models.CharField("Телефон", max_length=30, blank=True)
    roles = models.ManyToManyField(Role, blank=True, related_name="users")
    telegram_chat_id = models.CharField(max_length=64, blank=True)
    notify_settings = models.JSONField("Настройки уведомлений", default=dict, blank=True)
    deactivated_at = models.DateTimeField(null=True, blank=True)
    totp_secret = models.CharField(max_length=64, blank=True)
    mfa_enabled = models.BooleanField("Двухфакторный вход включён", default=False)

    class Meta:
        verbose_name = "Пользователь"
        verbose_name_plural = "Пользователи"

    @property
    def display_name(self) -> str:
        return self.get_full_name() or self.username

    def permission_codes(self) -> set[str]:
        cache = getattr(self, "_perm_codes", None)
        if cache is None:
            cache = set()
            for perms in self.roles.values_list("permissions", flat=True):
                cache.update(perms or [])
            self._perm_codes = cache
        return cache

    def has_code(self, code: str) -> bool:
        codes = self.permission_codes()
        return ALL in codes or code in codes

    @property
    def is_owner(self) -> bool:
        return ALL in self.permission_codes()


class Invitation(models.Model):
    """Приглашение сотрудника по одноразовой ссылке. Хранится только хэш токена."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="invitations")
    email = models.EmailField(blank=True)
    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150, blank=True)
    position = models.CharField(max_length=100, blank=True)
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    roles = models.ManyToManyField(Role, blank=True, related_name="+")
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    accepted_user = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def is_active(self) -> bool:
        from django.utils import timezone

        return not self.accepted_at and not self.revoked_at and self.expires_at > timezone.now()
