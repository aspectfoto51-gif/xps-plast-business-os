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
        ]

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
