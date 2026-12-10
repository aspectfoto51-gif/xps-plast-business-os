from rest_framework import serializers

from .models import Goal, GoalVersion, KpiValue
from .progress import kpi_progress

PLAN_FIELDS = ("target_value", "target_date", "base_value")


class GoalVersionSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source="author.display_name", default=None, read_only=True)

    class Meta:
        model = GoalVersion
        fields = ["number", "target_value", "target_date", "base_value", "comment", "author_name", "created_at"]


class KpiValueSerializer(serializers.ModelSerializer):
    class Meta:
        model = KpiValue
        fields = ["id", "goal", "kind", "period_start", "period_end", "value", "source", "created_at", "version"]
        read_only_fields = ["created_at"]

    def validate_goal(self, goal):
        if goal.organization_id != self.context["request"].user.organization_id:
            raise serializers.ValidationError("Цель не найдена.")
        return goal


class GoalSerializer(serializers.ModelSerializer):
    owner_name = serializers.CharField(source="owner.display_name", read_only=True)
    progress = serializers.SerializerMethodField()
    reason = serializers.CharField(write_only=True, required=False, allow_blank=True)

    class Meta:
        model = Goal
        fields = [
            "id",
            "parent",
            "level",
            "title",
            "description",
            "owner",
            "owner_name",
            "contributors",
            "start_date",
            "target_date",
            "priority",
            "status",
            "kpi_name",
            "unit",
            "direction",
            "base_value",
            "target_value",
            "fact_source",
            "plan_version",
            "progress",
            "version",
            "created_at",
            "updated_at",
            "reason",
        ]
        read_only_fields = ["plan_version", "created_at", "updated_at"]

    def get_progress(self, obj):
        fact = obj.kpi_values.filter(kind="fact", archived_at__isnull=True).order_by("-period_end").first()
        p = kpi_progress(obj.base_value, obj.target_value, fact.value if fact else None, obj.direction)
        return {
            "status": p.status,
            "percent": p.percent,
            "bar": p.bar,
            "formula": p.formula,
            "fact": fact.value if fact else None,
            "fact_date": fact.period_end if fact else None,
        }

    def validate(self, attrs):
        org_id = self.context["request"].user.organization_id
        for field in ("parent", "owner"):
            obj = attrs.get(field)
            if obj is not None and obj.organization_id != org_id:
                raise serializers.ValidationError({field: "Запись не найдена."})
        parent = attrs.get("parent")
        if self.instance and parent is not None:
            node = parent
            while node is not None:
                if node.pk == self.instance.pk:
                    raise serializers.ValidationError({"parent": "Цель не может быть вложена сама в себя."})
                node = node.parent
        if self.instance:
            changed = [f for f in PLAN_FIELDS if f in attrs and attrs[f] != getattr(self.instance, f)]
            if changed and not (attrs.get("reason") or "").strip():
                raise serializers.ValidationError(
                    {"reason": "Укажите причину изменения плана: будет создана новая версия цели."}
                )
            attrs["_plan_changed"] = bool(changed)
        return attrs

    def create(self, validated_data):
        validated_data.pop("reason", None)
        validated_data.pop("_plan_changed", None)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        validated_data.pop("reason", None)
        plan_changed = validated_data.pop("_plan_changed", False)
        if plan_changed:
            validated_data["plan_version"] = instance.plan_version + 1
        return super().update(instance, validated_data)
