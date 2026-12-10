from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.routers import DefaultRouter

from apps.audit.views import AuditEventViewSet
from apps.dashboard.views import home
from apps.identity import views as identity
from apps.notifications.views import NotificationViewSet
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
    path("auth/password-reset/<str:uidb64>/<str:token>/", identity.password_reset_confirm),
    path("dashboard/", home),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="schema")),
    path("", include(router.urls)),
]

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include(api)),
    path("healthz", lambda r: JsonResponse({"status": "ok"})),
]
