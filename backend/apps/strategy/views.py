from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.permissions import require
from apps.core.viewsets import OrgScopedViewSet

from .models import Goal, GoalVersion, KpiValue
from .serializers import GoalSerializer, GoalVersionSerializer, KpiValueSerializer


def _snapshot_version(goal, user, comment):
    GoalVersion.objects.create(
        goal=goal,
        number=goal.plan_version,
        target_value=goal.target_value,
        target_date=goal.target_date,
        base_value=goal.base_value,
        comment=comment,
        author=user,
    )


class GoalViewSet(OrgScopedViewSet):
    """Цели и этапы. Доступ только у пользователей с разрешением strategy.view (на сервере)."""

    queryset = Goal.objects.select_related("owner").prefetch_related("contributors")
    serializer_class = GoalSerializer
    filterset_fields = ["status", "level", "parent", "owner", "priority"]
    search_fields = ["title", "description"]
    ordering_fields = ["target_date", "priority", "title", "created_at"]

    def get_permissions(self):
        if self.action in ("list", "retrieve", "versions"):
            return [require("strategy.view")()]
        return [require("strategy.view", "strategy.edit")()]

    def after_create(self, obj):
        _snapshot_version(obj, self.request.user, "Исходный план")

    def after_update(self, obj, before):
        if obj.plan_version != before.get("plan_version"):
            _snapshot_version(obj, self.request.user, self.request.data.get("reason", ""))

    @action(detail=True, methods=["get"])
    def versions(self, request, pk=None):
        goal = self.get_object()
        return Response(GoalVersionSerializer(goal.versions.select_related("author"), many=True).data)


class KpiValueViewSet(OrgScopedViewSet):
    queryset = KpiValue.objects.all()
    serializer_class = KpiValueSerializer
    filterset_fields = ["goal", "kind"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [require("strategy.view")()]
        return [require("strategy.view", "strategy.edit")()]
