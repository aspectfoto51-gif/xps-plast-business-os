from django.contrib import admin

from .models import Holiday, Task


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ["number", "title", "type", "assignee", "status", "planned_end"]
    list_filter = ["status", "type", "priority"]
    search_fields = ["title"]


@admin.register(Holiday)
class HolidayAdmin(admin.ModelAdmin):
    list_display = ["date", "name", "is_working", "organization"]
