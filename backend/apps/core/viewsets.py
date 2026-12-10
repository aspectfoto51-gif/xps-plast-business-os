"""Базовый ViewSet: область организации, архивирование вместо удаления, проверка версии и аудит."""

from django.db import transaction
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.response import Response

from apps.audit.services import record, snapshot

from .exceptions import VersionConflict


class OrgScopedViewSet(viewsets.ModelViewSet):
    audit_reason_fields: tuple[str, ...] = ()

    def get_queryset(self):
        qs = super().get_queryset().filter(organization=self.request.user.organization)
        if self.request.query_params.get("archived") != "1":
            qs = qs.filter(archived_at__isnull=True)
        return qs

    def perform_create(self, serializer):
        with transaction.atomic():
            obj = serializer.save(
                organization=self.request.user.organization,
                created_by=self.request.user,
                updated_by=self.request.user,
            )
            record(self.request, obj, "create", after=snapshot(obj))
            self.after_create(obj)

    def after_create(self, obj):
        pass

    def perform_update(self, serializer):
        instance = serializer.instance
        expected = self.request.data.get("version")
        if expected is None:
            expected = (self.request.headers.get("If-Match") or "").strip('"') or None
        if expected is None or int(expected) != instance.version:
            raise VersionConflict()
        before = snapshot(instance)
        with transaction.atomic():
            obj = serializer.save(updated_by=self.request.user, version=instance.version + 1)
            record(
                self.request,
                obj,
                "update",
                before=before,
                after=snapshot(obj),
                reason=self.request.data.get("reason", ""),
            )
            self.after_update(obj, before)

    def after_update(self, obj, before: dict):
        pass

    def destroy(self, request, *args, **kwargs):
        obj = self.get_object()
        with transaction.atomic():
            obj.archived_at = timezone.now()
            obj.version += 1
            obj.updated_by = request.user
            obj.save(update_fields=["archived_at", "version", "updated_by", "updated_at"])
            record(request, obj, "archive", reason=request.data.get("reason", "") if hasattr(request, "data") else "")
        return Response(status=204)
