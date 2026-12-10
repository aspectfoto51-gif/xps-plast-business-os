from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import Department, Organization, Role, User
from .permissions_registry import ALL, PERMISSIONS


class RoleForm(forms.ModelForm):
    permissions = forms.MultipleChoiceField(
        label="Разрешения",
        choices=[(ALL, "Все разрешения (собственник)")] + list(PERMISSIONS.items()),
        widget=forms.CheckboxSelectMultiple,
        required=False,
    )

    class Meta:
        model = Role
        fields = ["organization", "code", "name", "permissions"]


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ["name", "timezone", "currency"]


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ["name", "organization", "head"]


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    form = RoleForm
    list_display = ["name", "code", "organization"]


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ["username", "last_name", "first_name", "position", "department", "is_active"]
    fieldsets = BaseUserAdmin.fieldsets + (
        ("Компания", {"fields": ("organization", "department", "position", "phone", "roles", "deactivated_at")}),
    )
    filter_horizontal = ["roles", "groups", "user_permissions"]
