import secrets
from datetime import timedelta

from django.conf import settings as dj_settings
from django.db.models import Q
from django.utils import timezone
from django.utils import timezone as dj_tz
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action, api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.core.exceptions import BusinessRuleError

from .delivery import DEFAULTS, prefs
from .models import Notification, TelegramCode
from .telegram import NotConfigured, SendError, send_message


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


# ---------- Telegram и настройки уведомлений ----------


@api_view(["GET", "PUT"])
def notify_settings(request):
    u = request.user
    if request.method == "PUT":
        clean = {}
        for k, default in DEFAULTS.items():
            if k in request.data:
                v = request.data[k]
                clean[k] = bool(v) if isinstance(default, bool) else max(0, min(23, int(v)))
        u.notify_settings = {**(u.notify_settings or {}), **clean}
        u.save(update_fields=["notify_settings"])
    return Response(
        {
            **prefs(u),
            "telegram_linked": bool(u.telegram_chat_id),
            "telegram_configured": bool(dj_settings.TELEGRAM_BOT_TOKEN),
        }
    )


@api_view(["POST", "DELETE"])
def telegram_link(request):
    u = request.user
    if request.method == "DELETE":
        u.telegram_chat_id = ""
        u.save(update_fields=["telegram_chat_id"])
        return Response({"linked": False})
    code = secrets.token_hex(4).upper()
    TelegramCode.objects.filter(user=u, used_at__isnull=True).delete()
    tc = TelegramCode.objects.create(user=u, code=code, expires_at=dj_tz.now() + timedelta(minutes=15))
    bot = dj_settings.TELEGRAM_BOT_USERNAME
    return Response(
        {
            "code": code,
            "expires_at": tc.expires_at,
            "bot": bot,
            "deep_link": f"https://t.me/{bot}?start={code}" if bot else None,
            "configured": bool(dj_settings.TELEGRAM_BOT_TOKEN),
        }
    )


@api_view(["POST"])
def telegram_test(request):
    if not request.user.telegram_chat_id:
        raise BusinessRuleError("Telegram не привязан.")
    try:
        send_message(request.user.telegram_chat_id, "✅ Тестовое сообщение XPS-PLAST")
    except NotConfigured as e:
        raise BusinessRuleError("Бот Telegram не настроен на сервере.") from e
    except SendError as e:
        raise BusinessRuleError(f"Telegram не принял сообщение: {e}") from e
    return Response({"sent": True})


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def telegram_webhook(request, secret: str):
    """Webhook бота: «/start КОД» привязывает чат, «/stop» отвязывает."""
    expected = dj_settings.TELEGRAM_WEBHOOK_SECRET
    if not expected or not secrets.compare_digest(secret, expected):
        return Response(status=404)
    msg = request.data.get("message") or {}
    chat_id, text = str((msg.get("chat") or {}).get("id", "")), (msg.get("text") or "").strip()
    if not chat_id:
        return Response({"ok": True})
    from apps.identity.models import User

    if text.startswith("/start"):
        code = text.removeprefix("/start").strip().upper()
        tc = (
            TelegramCode.objects.filter(code=code, used_at__isnull=True, expires_at__gt=dj_tz.now())
            .select_related("user")
            .first()
        )
        if tc is None:
            _reply(chat_id, "Код не найден или устарел. Получите новый в разделе «Настройки» → «Уведомления».")
            return Response({"ok": True})
        User.objects.filter(telegram_chat_id=chat_id).exclude(pk=tc.user_id).update(telegram_chat_id="")
        tc.user.telegram_chat_id = chat_id
        tc.user.save(update_fields=["telegram_chat_id"])
        tc.used_at = dj_tz.now()
        tc.save(update_fields=["used_at"])
        _reply(chat_id, f"Готово, {tc.user.display_name}! Уведомления XPS-PLAST будут приходить сюда.")
    elif text.startswith("/stop"):
        User.objects.filter(telegram_chat_id=chat_id).update(telegram_chat_id="")
        _reply(chat_id, "Уведомления отключены.")
    return Response({"ok": True})


def _reply(chat_id, text):
    try:
        send_message(chat_id, text)
    except (NotConfigured, SendError):
        pass
