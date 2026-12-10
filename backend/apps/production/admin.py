from django.contrib import admin

from apps.catalog.admin import OrgAdmin

from .models import CapacityNorm, Downtime, Resource


class NormInline(admin.TabularInline):
    model = CapacityNorm
    extra = 1
    exclude = ["organization", "created_by", "updated_by", "version", "archived_at"]


@admin.register(Resource)
class ResourceAdmin(OrgAdmin):
    list_display = ["name", "hours_per_shift", "shifts_per_day", "efficiency"]
    inlines = [NormInline]

    def save_formset(self, request, form, formset, change):
        for obj in formset.save(commit=False):
            obj.organization = request.user.organization
            obj.save()
        for obj in formset.deleted_objects:
            obj.delete()


@admin.register(Downtime)
class DowntimeAdmin(OrgAdmin):
    list_display = ["resource", "date", "hours", "reason"]
