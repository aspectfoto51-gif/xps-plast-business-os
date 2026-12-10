from django.contrib import admin

from .models import BomItem, BomVersion, Material, ProductType


class OrgAdmin(admin.ModelAdmin):
    """Справочники в админке: организация подставляется из пользователя."""

    exclude = ["organization", "created_by", "updated_by", "version", "archived_at"]

    def save_model(self, request, obj, form, change):
        if not change:
            obj.organization = request.user.organization
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)

    def get_queryset(self, request):
        return super().get_queryset(request).filter(organization=request.user.organization)


@admin.register(ProductType)
class ProductTypeAdmin(OrgAdmin):
    list_display = ["name", "technology", "min_length_mm", "max_length_mm", "max_width_mm", "base_price"]


@admin.register(Material)
class MaterialAdmin(OrgAdmin):
    list_display = ["sku", "name", "kind", "unit", "price", "min_stock", "lead_time_days"]
    list_filter = ["kind"]
    search_fields = ["sku", "name"]


class BomItemInline(admin.TabularInline):
    model = BomItem
    extra = 1


@admin.register(BomVersion)
class BomVersionAdmin(OrgAdmin):
    list_display = ["__str__", "valid_from", "approved"]
    inlines = [BomItemInline]
