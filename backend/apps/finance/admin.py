from django.contrib import admin

from apps.catalog.admin import OrgAdmin

from .models import Account, Category


@admin.register(Account)
class AccountAdmin(OrgAdmin):
    list_display = ["name", "kind", "opening_balance", "opening_date"]


@admin.register(Category)
class CategoryAdmin(OrgAdmin):
    list_display = ["name", "direction", "group"]
    list_filter = ["direction", "group"]
