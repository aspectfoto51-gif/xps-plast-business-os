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
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Организация"
        verbose_name_plural = "Организации"

    def __str__(self) -> str:
        return self.name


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
    deactivated_at = models.DateTimeField(null=True, blank=True)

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
