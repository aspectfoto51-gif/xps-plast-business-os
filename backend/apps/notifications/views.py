from datetime import timedelta

from django.db.models import Q
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import Notification


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = [
            "id",
            "kind",
            "level",
            "title",
            "body",
            "entity_type",
            "entity_id",
            "read_at",
            "snoozed_until",
            "created_at",
        ]


class NotificationViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = NotificationSerializer
    filterset_fields = ["level", "kind"]

    def get_queryset(self):
        qs = Notification.objects.filter(user=self.request.user)
        if self.request.query_params.get("unread") == "1":
            now = timezone.now()
            qs = qs.filter(read_at__isnull=True).filter(Q(snoozed_until__isnull=True) | Q(snoozed_until__lte=now))
        return qs

    @action(detail=True, methods=["post"])
    def read(self, request, pk=None):
        n = self.get_queryset().get(pk=pk)
        n.read_at = n.read_at or timezone.now()
        n.save(update_fields=["read_at"])
        return Response(NotificationSerializer(n).data)

    @action(detail=True, methods=["post"])
    def snooze(self, request, pk=None):
        n = self.get_queryset().get(pk=pk)
        hours = int(request.data.get("hours", 24))
        n.snoozed_until = timezone.now() + timedelta(hours=max(1, min(hours, 24 * 14)))
        n.save(update_fields=["snoozed_until"])
        return Response(NotificationSerializer(n).data)

    @action(detail=False, methods=["post"], url_path="read-all")
    def read_all(self, request):
        count = self.get_queryset().filter(read_at__isnull=True).update(read_at=timezone.now())
        return Response({"updated": count})

    @action(detail=False, methods=["get"], url_path="unread-count")
    def unread_count(self, request):
        now = timezone.now()
        count = (
            Notification.objects.filter(user=request.user, read_at__isnull=True)
            .filter(Q(snoozed_until__isnull=True) | Q(snoozed_until__lte=now))
            .count()
        )
        return Response({"count": count})
