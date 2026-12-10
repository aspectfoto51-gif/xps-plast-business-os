from django.apps import AppConfig


class SignalsConfig(AppConfig):
    name = "apps.signals"
    verbose_name = "Сигналы и риски"

    def ready(self):
        from . import handlers  # noqa: F401 — регистрация обработчиков outbox
