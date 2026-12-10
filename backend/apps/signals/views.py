from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.audit.services import record
from apps.core.exceptions import BusinessRuleError

from .engine import run_rules
from .models import Signal


class SignalSerializer(serializers.ModelSerializer):
    level_label = serializers.CharField(source="get_level_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    responsible_name = serializers.CharField(source="responsible.display_name", default=None, read_only=True)
    resolved_by_name = serializers.CharField(source="resolved_by.display_name", default=None, read_only=True)

    class Meta:
        model = Signal
        fields = [
            "id",
            "rule",
            "level",
            "level_label",
            "title",
            "message",
            "formula",
            "values",
            "link",
            "status",
            "status_label",
            "first_seen",
            "last_seen",
            "calculated_on",
            "occurrences",
            "responsible_name",
            "resolved_at",
            "resolved_by_name",
            "resolution",
        ]


class SignalViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Активные риски видит тот, у кого есть право на соответствующий раздел."""

    serializer_class = SignalSerializer
    filterset_fields = ["status", "level", "rule"]

    def get_queryset(self):
        u = self.request.user
        qs = Signal.objects.filter(organization=u.organization).select_related("responsible", "resolved_by")
        allowed = [a for a in qs.values_list("audience", flat=True).distinct() if u.has_code(a)]
        from django.db.models import Q

        return qs.filter(Q(audience__in=allowed) | Q(responsible=u)).order_by("status", "-last_seen")

    @action(detail=True, methods=["post"])
    def dismiss(self, request, pk=None):
        """Ручное закрытие риска с обоснованием."""
        s = self.get_object()
        reason = request.data.get("reason", "").strip()
        if not reason:
            raise BusinessRuleError("Укажите обоснование.", field_errors={"reason": ["Обязательно."]})
        s.status, s.resolution, s.resolved_by, s.resolved_at = (
            Signal.Status.DISMISSED,
            reason,
            request.user,
            timezone.now(),
        )
        s.save()
        record(request, s, "dismiss", reason=reason)
        return Response(self.get_serializer(s).data)

    @action(detail=False, methods=["post"], url_path="recalculate")
    def recalculate(self, request):
        return Response(run_rules(request.user.organization))
