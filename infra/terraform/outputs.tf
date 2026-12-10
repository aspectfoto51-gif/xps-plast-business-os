output "public_ip" {
  description = "Внешний IP: создайте A-запись домена на этот адрес"
  value       = yandex_vpc_address.app.external_ipv4_address[0].address
}

output "registry" {
  description = "GitHub → Settings → Environments → переменная YC_REGISTRY"
  value       = "cr.yandex/${yandex_container_registry.main.id}"
}

output "db_host" {
  value = "c-${yandex_mdb_postgresql_cluster.main.id}.rw.mdb.yandexcloud.net"
}

output "backup_bucket" {
  value = yandex_storage_bucket.backups.bucket
}

output "lockbox_secret_id" {
  value = yandex_lockbox_secret.app.id
}

output "ci_sa_json_key" {
  description = "GitHub → Settings → Environments → секрет YC_SA_JSON_KEY (terraform output -raw ci_sa_json_key)"
  sensitive   = true
  value = jsonencode({
    id                 = yandex_iam_service_account_key.ci.id
    service_account_id = yandex_iam_service_account.ci.id
    created_at         = yandex_iam_service_account_key.ci.created_at
    key_algorithm      = yandex_iam_service_account_key.ci.key_algorithm
    public_key         = yandex_iam_service_account_key.ci.public_key
    private_key        = yandex_iam_service_account_key.ci.private_key
  })
}
