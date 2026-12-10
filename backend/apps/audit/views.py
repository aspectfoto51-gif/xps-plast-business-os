from rest_framework import serializers, viewsets

from apps.core.permissions import require

from .models import AuditEvent


class AuditEventSerializer(serializers.ModelSerializer):
    actor_name = serializers.CharField(source="actor.display_name", default=None, read_only=True)

    class Meta:
        model = AuditEvent
        fields = [
            "id",
            "actor",
            "actor_name",
            "acting_role",
            "entity_type",
            "entity_id",
            "entity_label",
            "action",
            "changes",
            "reason",
            "created_at",
        ]


class AuditEventViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = AuditEventSerializer
    permission_classes = [require("audit.view")]
    filterset_fields = ["entity_type", "entity_id", "actor", "action"]

    def get_queryset(self):
        return AuditEvent.objects.filter(organization=self.request.user.organization).select_related("actor")
