from django.contrib import admin

from apps.catalog.admin import OrgAdmin

from .models import Warehouse


@admin.register(Warehouse)
class WarehouseAdmin(OrgAdmin):
    list_display = ["name"]
