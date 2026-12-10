from django.contrib import admin

from .models import Goal, GoalVersion, KpiValue


class GoalVersionInline(admin.TabularInline):
    model = GoalVersion
    extra = 0
    readonly_fields = ["number", "target_value", "target_date", "base_value", "comment", "author", "created_at"]
    can_delete = False


@admin.register(Goal)
class GoalAdmin(admin.ModelAdmin):
    list_display = ["title", "level", "owner", "status", "target_date"]
    list_filter = ["status", "level"]
    inlines = [GoalVersionInline]


admin.site.register(KpiValue)
