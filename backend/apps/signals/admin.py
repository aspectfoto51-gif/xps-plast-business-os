from django.contrib import admin

from .models import Signal


@admin.register(Signal)
class SignalAdmin(admin.ModelAdmin):
    list_display = ["title", "level", "status", "last_seen"]
    list_filter = ["level", "status", "rule"]

    def has_add_permission(self, request):
        return False
