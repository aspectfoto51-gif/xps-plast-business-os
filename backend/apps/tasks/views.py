from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.core.exceptions import BusinessRuleError
from apps.core.viewsets import OrgScopedViewSet

from .models import Task, TaskDependency
from .permissions import can_edit, visible_tasks
from .serializers import DependencySerializer, PreviewRescheduleSerializer, TaskCommentSerializer, TaskSerializer
from .services import (
    add_dependency,
    apply_status_side_effects,
    next_number,
    notify_assignment,
    notify_due_change,
    preview_reschedule,
)


class TaskViewSet(OrgScopedViewSet):
    serializer_class = TaskSerializer
    queryset = Task.objects.all()
    filterset_fields = {
        "status": ["exact", "in"],
        "type": ["exact"],
        "assignee": ["exact"],
        "department": ["exact"],
        "goal": ["exact"],
        "priority": ["exact"],
        "planned_end": ["gte", "lte", "isnull"],
        "planned_start": ["gte", "lte", "isnull"],
    }
    search_fields = ["title", "description"]
    ordering_fields = ["planned_end", "priority", "number", "created_at", "updated_at"]
    ordering = ["planned_end", "priority"]

    def get_queryset(self):
        qs = visible_tasks(self.request.user).select_related("assignee", "initiator", "goal", "department")
        qs = qs.prefetch_related("predecessor_links")
        if self.request.query_params.get("archived") != "1":
            qs = qs.filter(archived_at__isnull=True)
        if self.request.query_params.get("mine") == "1":
            qs = qs.filter(assignee=self.request.user)
        return qs

    def perform_create(self, serializer):
        user = self.request.user
        with transaction.atomic():
            number = next_number(user.organization)
            assignee = serializer.validated_data.get("assignee", user)
            status = serializer.validated_data.get("status", Task.Status.TODO)
            task = serializer.save(
                organization=user.organization,
                number=number,
                initiator=user,
                assignee=assignee,
                created_by=user,
                updated_by=user,
            )
            if status != Task.Status.TODO:
                apply_status_side_effects(task, Task.Status.TODO, status, timezone.now())
                task.save(update_fields=["actual_start", "actual_end"])
            from apps.audit.services import record, snapshot

            record(self.request, task, "create", after=snapshot(task))
            notify_assignment(task, user)

    def perform_update(self, serializer):
        task = serializer.instance
        if not can_edit(self.request.user, task):
            raise PermissionDenied("Изменять задачу может исполнитель, инициатор или руководитель отдела.")
        old = {"status": task.status, "assignee_id": task.assignee_id, "planned_end": task.planned_end}
        new_status = serializer.validated_data.get("status", task.status)
        if new_status != old["status"]:
            apply_status_side_effects(task, old["status"], new_status, timezone.now())
        super().perform_update(serializer)
        task.refresh_from_db()
        if task.assignee_id != old["assignee_id"]:
            notify_assignment(task, self.request.user)
        if task.planned_end != old["planned_end"]:
            notify_due_change(task, self.request.user, old["planned_end"])

    def destroy(self, request, *args, **kwargs):
        task = self.get_object()
        if not can_edit(request.user, task):
            raise PermissionDenied()
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=["post"])
    def restore(self, request, pk=None):
        task = visible_tasks(request.user).get(pk=pk)
        if not can_edit(request.user, task):
            raise PermissionDenied()
        task.archived_at = None
        task.version += 1
        task.save(update_fields=["archived_at", "version", "updated_at"])
        return Response(TaskSerializer(task, context={"request": request}).data)

    @extend_schema(request=PreviewRescheduleSerializer, responses={200: dict})
    @action(detail=True, methods=["post"], url_path="preview-reschedule")
    def preview_reschedule(self, request, pk=None):
        task = self.get_object()
        s = PreviewRescheduleSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        data = s.validated_data
        return Response(
            preview_reschedule(
                task, data.get("planned_start", task.planned_start), data.get("planned_end", task.planned_end)
            )
        )

    @action(detail=True, methods=["get", "post"], serializer_class=TaskCommentSerializer)
    def comments(self, request, pk=None):
        task = self.get_object()
        if request.method == "POST":
            s = TaskCommentSerializer(data=request.data)
            s.is_valid(raise_exception=True)
            s.save(task=task, author=request.user)
            return Response(s.data, status=201)
        return Response(TaskCommentSerializer(task.comments.select_related("author"), many=True).data)

    @action(detail=False, methods=["get"])
    def gantt(self, request):
        """Задачи с датами и связи между ними для диаграммы Ганта."""
        tasks = self.filter_queryset(self.get_queryset()).filter(planned_end__isnull=False)[:2000]
        ids = [t.pk for t in tasks]
        links = TaskDependency.objects.filter(predecessor_id__in=ids, successor_id__in=ids)
        return Response(
            {
                "tasks": TaskSerializer(tasks, many=True, context={"request": request}).data,
                "links": DependencySerializer(links, many=True).data,
            }
        )


class DependencyCreateSerializer(serializers.Serializer):
    predecessor = serializers.UUIDField()
    successor = serializers.UUIDField()
    lag_days = serializers.IntegerField(default=0, min_value=-365, max_value=365)


class DependencyViewSet(OrgScopedViewSet):
    serializer_class = DependencySerializer
    queryset = TaskDependency.objects.all()
    http_method_names = ["get", "post", "delete"]
    filterset_fields = ["predecessor", "successor"]

    def get_queryset(self):
        visible = visible_tasks(self.request.user).values("pk")
        return TaskDependency.objects.filter(predecessor__in=visible, successor__in=visible)

    @extend_schema(request=DependencyCreateSerializer, responses={201: DependencySerializer})
    def create(self, request, *args, **kwargs):
        s = DependencyCreateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        tasks = visible_tasks(request.user)
        try:
            pred = tasks.get(pk=s.validated_data["predecessor"])
            succ = tasks.get(pk=s.validated_data["successor"])
        except Task.DoesNotExist as exc:
            raise BusinessRuleError("Задача не найдена.") from exc
        if not (can_edit(request.user, pred) or can_edit(request.user, succ)):
            raise PermissionDenied()
        dep = add_dependency(pred, succ, s.validated_data["lag_days"])
        return Response(DependencySerializer(dep).data, status=201)

    def destroy(self, request, *args, **kwargs):
        dep = self.get_object()
        dep.delete()
        return Response(status=204)
