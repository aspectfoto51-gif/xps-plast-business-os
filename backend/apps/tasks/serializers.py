from rest_framework import serializers

from .models import Task, TaskComment, TaskDependency


class TaskSerializer(serializers.ModelSerializer):
    assignee_name = serializers.CharField(source="assignee.display_name", default=None, read_only=True)
    initiator_name = serializers.CharField(source="initiator.display_name", read_only=True)
    goal_title = serializers.SerializerMethodField()
    is_overdue = serializers.SerializerMethodField()
    predecessors = serializers.SerializerMethodField()
    reason = serializers.CharField(write_only=True, required=False, allow_blank=True)

    class Meta:
        model = Task
        fields = [
            "id",
            "number",
            "title",
            "description",
            "type",
            "parent",
            "goal",
            "goal_title",
            "initiator",
            "initiator_name",
            "assignee",
            "assignee_name",
            "watchers",
            "department",
            "priority",
            "status",
            "planned_start",
            "planned_end",
            "actual_start",
            "actual_end",
            "estimate_hours",
            "weight",
            "checklist",
            "labels",
            "cancel_reason",
            "is_overdue",
            "predecessors",
            "version",
            "created_at",
            "updated_at",
            "archived_at",
            "reason",
        ]
        read_only_fields = [
            "number",
            "initiator",
            "actual_start",
            "actual_end",
            "created_at",
            "updated_at",
            "archived_at",
        ]

    def get_goal_title(self, obj):
        user = self.context["request"].user
        return obj.goal.title if obj.goal_id and user.has_code("strategy.view") else None

    def get_is_overdue(self, obj):
        from apps.tasks.jobs import is_overdue

        return is_overdue(obj)

    def get_predecessors(self, obj):
        return [{"id": link.predecessor_id, "lag_days": link.lag_days} for link in obj.predecessor_links.all()]

    def validate_checklist(self, value):
        if not isinstance(value, list) or any(not isinstance(i, dict) or "text" not in i for i in value):
            raise serializers.ValidationError("Неверный формат чек-листа.")
        return [{"text": str(i["text"])[:300], "done": bool(i.get("done"))} for i in value]

    def validate(self, attrs):
        user = self.context["request"].user
        org_id = user.organization_id
        for field in ("goal", "parent", "assignee", "department"):
            obj = attrs.get(field)
            if obj is not None and getattr(obj, "organization_id", org_id) != org_id:
                raise serializers.ValidationError({field: "Запись не найдена."})
        if attrs.get("goal") is not None and not user.has_code("strategy.view"):
            raise serializers.ValidationError({"goal": "Нет доступа к стратегии."})
        if attrs.get("type") == Task.Type.STRATEGIC and not user.has_code("strategy.view"):
            raise serializers.ValidationError({"type": "Стратегические задачи доступны только собственникам."})

        start = attrs.get("planned_start", getattr(self.instance, "planned_start", None))
        end = attrs.get("planned_end", getattr(self.instance, "planned_end", None))
        if start and end and start > end:
            raise serializers.ValidationError({"planned_end": "Срок раньше даты начала."})

        status = attrs.get("status")
        if status == Task.Status.CANCELLED and (not self.instance or self.instance.status != Task.Status.CANCELLED):
            reason = (attrs.get("cancel_reason") or "").strip()
            if not reason:
                raise serializers.ValidationError({"cancel_reason": "Укажите причину отмены."})
        attrs.pop("reason", None)
        return attrs


class TaskCommentSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source="author.display_name", read_only=True)

    class Meta:
        model = TaskComment
        fields = ["id", "author", "author_name", "text", "created_at"]
        read_only_fields = ["author", "created_at"]


class DependencySerializer(serializers.ModelSerializer):
    class Meta:
        model = TaskDependency
        fields = ["id", "predecessor", "successor", "lag_days"]


class PreviewRescheduleSerializer(serializers.Serializer):
    planned_start = serializers.DateField(allow_null=True, required=False)
    planned_end = serializers.DateField(allow_null=True, required=False)
