from django.contrib import admin

from apps.catalog.admin import OrgAdmin

from .models import Customer, Deal, Order


@admin.register(Customer)
class CustomerAdmin(OrgAdmin):
    list_display = ["name", "phone", "email", "source", "manager"]
    search_fields = ["name", "phone", "email", "inn"]


@admin.register(Deal)
class DealAdmin(OrgAdmin):
    list_display = ["title", "customer", "status", "amount", "probability"]
    list_filter = ["status"]


@admin.register(Order)
class OrderAdmin(OrgAdmin):
    list_display = ["number", "customer", "status", "payment_status", "due_date"]
    list_filter = ["status", "payment_status"]
    readonly_fields = ["status", "spec_version"]
