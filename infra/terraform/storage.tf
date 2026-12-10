# Ежедневные зашифрованные логические копии вне VM (ТЗ, раздел 15)

resource "random_id" "bucket" {
  byte_length = 4
}

resource "yandex_iam_service_account" "backup" {
  name        = "${local.name}-backup"
  description = "Загрузка резервных копий в Object Storage"
}

resource "yandex_resourcemanager_folder_iam_member" "backup_storage" {
  folder_id = var.folder_id
  role      = "storage.editor"
  member    = "serviceAccount:${yandex_iam_service_account.backup.id}"
}

resource "yandex_resourcemanager_folder_iam_member" "backup_kms" {
  folder_id = var.folder_id
  role      = "kms.keys.encrypterDecrypter"
  member    = "serviceAccount:${yandex_iam_service_account.backup.id}"
}

resource "yandex_iam_service_account_static_access_key" "backup" {
  service_account_id = yandex_iam_service_account.backup.id
  description        = "Ключ S3 для контейнера backup"
}

resource "yandex_kms_symmetric_key" "backup" {
  name              = "${local.name}-backup"
  default_algorithm = "AES_256"
  rotation_period   = "8760h"
}

resource "yandex_storage_bucket" "backups" {
  bucket     = "${local.name}-backups-${random_id.bucket.hex}"
  access_key = yandex_iam_service_account_static_access_key.backup.access_key
  secret_key = yandex_iam_service_account_static_access_key.backup.secret_key

  versioning {
    enabled = true
  }

  lifecycle_rule {
    id      = "retention"
    enabled = true
    expiration {
      days = var.backup_retention_days
    }
    noncurrent_version_expiration {
      days = 7
    }
  }

  server_side_encryption_configuration {
    rule {
      apply_server_side_encryption_by_default {
        kms_master_key_id = yandex_kms_symmetric_key.backup.id
        sse_algorithm     = "aws:kms"
      }
    }
  }

  depends_on = [
    yandex_resourcemanager_folder_iam_member.backup_storage,
    yandex_resourcemanager_folder_iam_member.backup_kms,
  ]
}
