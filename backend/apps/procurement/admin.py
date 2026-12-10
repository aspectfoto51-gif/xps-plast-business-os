from django.contrib import admin

from apps.catalog.admin import OrgAdmin

from .models import Supplier, SupplierPrice


@admin.register(Supplier)
class SupplierAdmin(OrgAdmin):
    list_display = ["name", "inn", "phone", "lead_time_days"]
    search_fields = ["name", "inn"]


@admin.register(SupplierPrice)
class SupplierPriceAdmin(OrgAdmin):
    list_display = ["supplier", "material", "price", "min_batch", "valid_from"]
