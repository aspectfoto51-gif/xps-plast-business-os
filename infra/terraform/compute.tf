resource "yandex_container_registry" "main" {
  name = local.name
}

# Сервисный аккаунт VM: читать секреты и скачивать образы. Ничего больше.
resource "yandex_iam_service_account" "vm" {
  name = "${local.name}-vm"
}

resource "yandex_resourcemanager_folder_iam_member" "vm_puller" {
  folder_id = var.folder_id
  role      = "container-registry.images.puller"
  member    = "serviceAccount:${yandex_iam_service_account.vm.id}"
}

resource "yandex_lockbox_secret_iam_member" "vm_secrets" {
  secret_id = yandex_lockbox_secret.app.id
  role      = "lockbox.payloadViewer"
  member    = "serviceAccount:${yandex_iam_service_account.vm.id}"
}

# Сервисный аккаунт CI: только загрузка образов в реестр
resource "yandex_iam_service_account" "ci" {
  name = "${local.name}-ci"
}

resource "yandex_container_registry_iam_binding" "ci_pusher" {
  registry_id = yandex_container_registry.main.id
  role        = "container-registry.images.pusher"
  members     = ["serviceAccount:${yandex_iam_service_account.ci.id}"]
}

resource "yandex_iam_service_account_key" "ci" {
  service_account_id = yandex_iam_service_account.ci.id
  description        = "GitHub Actions: секрет YC_SA_JSON_KEY"
}

data "yandex_compute_image" "ubuntu" {
  family = "ubuntu-2404-lts"
}

resource "yandex_vpc_address" "app" {
  name                = local.name
  deletion_protection = var.env == "prod"
  external_ipv4_address {
    zone_id = var.zone
  }
}

resource "yandex_compute_instance" "app" {
  name                      = local.name
  hostname                  = local.name
  platform_id               = "standard-v3"
  zone                      = var.zone
  service_account_id        = yandex_iam_service_account.vm.id
  allow_stopping_for_update = true

  resources {
    cores         = var.vm_cores
    memory        = var.vm_memory_gb
    core_fraction = 100
  }

  boot_disk {
    initialize_params {
      image_id = data.yandex_compute_image.ubuntu.id
      size     = var.vm_disk_gb
      type     = "network-ssd"
    }
  }

  network_interface {
    subnet_id          = yandex_vpc_subnet.app.id
    nat                = true
    nat_ip_address     = yandex_vpc_address.app.external_ipv4_address[0].address
    security_group_ids = [yandex_vpc_security_group.app.id]
  }

  metadata = {
    serial-port-enable = "0"
    user-data = templatefile("${path.module}/cloud-init.yaml", {
      ssh_public_key = var.ssh_public_key
      env            = var.env
      domain         = var.domain
      lockbox_id     = yandex_lockbox_secret.app.id
      registry       = "cr.yandex/${yandex_container_registry.main.id}"
      db_host        = "c-${yandex_mdb_postgresql_cluster.main.id}.rw.mdb.yandexcloud.net"
      backup_bucket  = yandex_storage_bucket.backups.bucket
    })
  }
}

# Ежедневные снимки диска VM: конфигурация, сертификаты, том Redis (7 последних)
resource "yandex_compute_snapshot_schedule" "app" {
  name = "${local.name}-daily"
  schedule_policy {
    expression = "0 2 * * *"
  }
  snapshot_count = 7
  disk_ids       = [yandex_compute_instance.app.boot_disk[0].disk_id]
}
