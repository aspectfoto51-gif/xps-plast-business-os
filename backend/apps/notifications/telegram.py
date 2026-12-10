"""Telegram — дополнительный канал. Без токена бота доставка помечается «пропущено», внутреннее уведомление остаётся."""

import json
import urllib.error
import urllib.request

from django.conf import settings


class NotConfigured(Exception):
    pass


class SendError(Exception):
    pass


def send_message(chat_id: str, text: str) -> None:
    token = getattr(settings, "TELEGRAM_BOT_TOKEN", "")
    if not token:
        raise NotConfigured("TELEGRAM_BOT_TOKEN не задан")
    body = json.dumps(
        {"chat_id": chat_id, "text": text[:4000], "parse_mode": "HTML", "disable_web_page_preview": True}
    ).encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage", data=body, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 — фиксированный https-адрес API
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise SendError(f"HTTP {e.code}: {e.read()[:300]!r}") from e
    except OSError as e:
        raise SendError(str(e)) from e
    if not data.get("ok"):
        raise SendError(str(data)[:300])
