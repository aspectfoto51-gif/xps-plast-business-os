from rest_framework import serializers

from .models import Department, User
from .permissions_registry import PERMISSIONS


class UserBriefSerializer(serializers.ModelSerializer):
    display_name = serializers.CharField(read_only=True)

    class Meta:
        model = User
        fields = ["id", "username", "display_name", "position", "department"]


class MeSerializer(serializers.ModelSerializer):
    display_name = serializers.CharField(read_only=True)
    permissions = serializers.SerializerMethodField()
    roles = serializers.SerializerMethodField()
    organization = serializers.SerializerMethodField()
    mfa_setup_required = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "display_name",
            "email",
            "position",
            "department",
            "roles",
            "permissions",
            "organization",
            "mfa_enabled",
            "mfa_setup_required",
            "telegram_chat_id",
        ]

    def get_mfa_setup_required(self, obj):
        from .mfa import needs_mfa_setup

        return needs_mfa_setup(obj)

    def get_permissions(self, obj):
        return sorted(PERMISSIONS) if obj.is_owner else sorted(obj.permission_codes())

    def get_roles(self, obj):
        return [{"code": r.code, "name": r.name} for r in obj.roles.all()]

    def get_organization(self, obj):
        org = obj.organization
        return {"id": org.id, "name": org.name, "timezone": org.timezone} if org else None


class DepartmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Department
        fields = ["id", "name", "head"]


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(trim_whitespace=False)


class StaffSerializer(serializers.ModelSerializer):
    """Сотрудник для экрана «Настройки → Сотрудники»."""

    display_name = serializers.CharField(read_only=True)
    roles = serializers.SlugRelatedField(slug_field="code", many=True, read_only=True)
    department_name = serializers.CharField(source="department.name", default=None, read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "display_name",
            "first_name",
            "last_name",
            "email",
            "phone",
            "position",
            "department",
            "department_name",
            "roles",
            "is_active",
            "deactivated_at",
            "mfa_enabled",
            "last_login",
        ]


class InvitationSerializer(serializers.Serializer):
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    position = serializers.CharField(max_length=100, required=False, allow_blank=True)
    department = serializers.UUIDField(required=False, allow_null=True)
    roles = serializers.ListField(child=serializers.CharField(), allow_empty=True)


class AcceptInvitationSerializer(serializers.Serializer):
    username = serializers.RegexField(
        r"^[\w.@+-]{3,150}$", error_messages={"invalid": "Только буквы, цифры и . @ + - _"}
    )
    password = serializers.CharField(min_length=10, trim_whitespace=False)


class PasswordResetRequestSerializer(serializers.Serializer):
    login = serializers.CharField(max_length=254, help_text="Логин или почта")


class RecoveryEmailSerializer(serializers.Serializer):
    email = serializers.EmailField(allow_blank=True)
    password = serializers.CharField(trim_whitespace=False, help_text="Текущий пароль")
