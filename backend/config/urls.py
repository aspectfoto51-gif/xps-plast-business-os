from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.routers import DefaultRouter

from apps.audit.views import AuditEventViewSet
from apps.catalog import views as catalog
from apps.core import health
from apps.dashboard.views import home
from apps.dataimport import views as dataimport
from apps.finance import views as finance
from apps.identity import views as identity
from apps.inventory import views as inventory
from apps.notifications import views as notif
from apps.notifications.views import NotificationViewSet
from apps.procurement import views as procurement
from apps.production import views as production
from apps.reports import views as reports
from apps.sales import views as sales
from apps.signals.views import SignalViewSet
from apps.strategy.views import GoalViewSet, KpiValueViewSet
from apps.tasks.views import DependencyViewSet, TaskViewSet

router = DefaultRouter()
router.register("users", identity.UserViewSet, basename="user")
router.register("staff", identity.StaffViewSet, basename="staff")
router.register("departments", identity.DepartmentViewSet, basename="department")
router.register("goals", GoalViewSet, basename="goal")
router.register("kpi-values", KpiValueViewSet, basename="kpi-value")
router.register("tasks", TaskViewSet, basename="task")
router.register("task-dependencies", DependencyViewSet, basename="task-dependency")
router.register("notifications", NotificationViewSet, basename="notification")
router.register("audit-events", AuditEventViewSet, basename="audit-event")
router.register("product-types", catalog.ProductTypeViewSet, basename="product-type")
router.register("materials", catalog.MaterialViewSet, basename="material")
router.register("boms", catalog.BomViewSet, basename="bom")
router.register("customers", sales.CustomerViewSet, basename="customer")
router.register("deals", sales.DealViewSet, basename="deal")
router.register("orders", sales.OrderViewSet, basename="order")
router.register("production-jobs", production.JobViewSet, basename="production-job")
router.register("resources", production.ResourceViewSet, basename="resource")
router.register("downtimes", production.DowntimeViewSet, basename="downtime")
router.register("stock-movements", inventory.MovementViewSet, basename="stock-movement")
router.register("suppliers", procurement.SupplierViewSet, basename="supplier")
router.register("purchase-orders", procurement.PurchaseOrderViewSet, basename="purchase-order")
router.register("accounts", finance.AccountViewSet, basename="account")
router.register("finance-categories", finance.CategoryViewSet, basename="finance-category")
router.register("planned-payments", finance.PlannedViewSet, basename="planned-payment")
router.register("transactions", finance.TransactionViewSet, basename="transaction")
router.register("budgets", finance.BudgetViewSet, basename="budget")
router.register("signals", SignalViewSet, basename="signal")

admin.site.site_header = "XPS-PLAST · администрирование"

api = [
    path("auth/csrf/", identity.csrf),
    path("auth/login/", identity.login_view),
    path("auth/logout/", identity.logout_view),
    path("auth/me/", identity.me),
    path("auth/mfa/verify/", identity.mfa_verify),
    path("auth/mfa/setup/", identity.mfa_setup),
    path("auth/mfa/enable/", identity.mfa_enable),
    path("auth/invitations/<str:token>/", identity.invitation),
    path("auth/password-reset/", identity.password_reset_request),
    path("auth/password-reset/<str:uidb64>/<str:token>/", identity.password_reset_confirm),
    path("auth/recovery/", identity.recovery_settings),
    path("auth/notify-settings/", notif.notify_settings),
    path("org-settings/", identity.org_settings),
    path("data-import/", dataimport.kinds),
    path("data-import/<str:kind>/template/", dataimport.template),
    path("data-import/<str:kind>/preview/", dataimport.preview),
    path("data-import/<str:kind>/confirm/", dataimport.confirm),
    path("auth/telegram/", notif.telegram_link),
    path("auth/telegram/test/", notif.telegram_test),
    path("telegram/webhook/<str:secret>/", notif.telegram_webhook),
    path("reports/weekly/", reports.weekly),
    path("analytics/<str:section>/", reports.analytics_view),
    path("dashboard/", home),
    path("sales/dashboard/", sales.sales_dashboard),
    path("production/load/", production.load_view),
    path("production/summary/", production.production_summary),
    path("stock/balances/", inventory.balances),
    path("finance/cashflow/", finance.cashflow_report),
    path("finance/pnl/", finance.pnl_report),
    path("finance/plan-fact/", finance.plan_fact_report),
    path("finance/forecast/", finance.forecast_report),
    path("finance/what-if/", finance.what_if_view),
    path("finance/goal-plan/", finance.goal_plan_view),
    path("finance/summary/", finance.finance_summary),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="schema")),
    path("", include(router.urls)),
]

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include(api)),
    path("healthz", health.healthz),
    path("readyz", health.readiness),
]
