# Все секреты приложения — в Lockbox. VM читает их при каждом деплое (infra/deploy.sh), в Git их нет.

resource "random_password" "django" {
  length  = 64
  special = false
}

resource "random_password" "backup" {
  length  = 48
  special = false
}

resource "random_password" "telegram_webhook" {
  length  = 32
  special = false
}

resource "yandex_lockbox_secret" "app" {
  name                = "${local.name}-app"
  deletion_protection = var.env == "prod"
}

locals {
  secrets = {
    DJANGO_SECRET_KEY       = random_password.django.result
    POSTGRES_PASSWORD       = random_password.db.result
    BACKUP_PASSPHRASE       = random_password.backup.result
    AWS_ACCESS_KEY_ID       = yandex_iam_service_account_static_access_key.backup.access_key
    AWS_SECRET_ACCESS_KEY   = yandex_iam_service_account_static_access_key.backup.secret_key
    TELEGRAM_WEBHOOK_SECRET = random_password.telegram_webhook.result
    TELEGRAM_BOT_TOKEN      = var.telegram_bot_token
    TELEGRAM_BOT_USERNAME   = var.telegram_bot_username
    EMAIL_HOST_USER         = var.smtp_user
    EMAIL_HOST_PASSWORD     = var.smtp_password
  }
  # Пустые значения (Telegram, почта не настроены) в Lockbox не пишем — их можно добавить позже новой версией секрета
  secret_keys = toset(nonsensitive([for k, v in local.secrets : k if v != ""]))
}

resource "yandex_lockbox_secret_version" "app" {
  secret_id = yandex_lockbox_secret.app.id

  dynamic "entries" {
    for_each = local.secret_keys
    content {
      key        = entries.value
      text_value = local.secrets[entries.value]
    }
  }
}
