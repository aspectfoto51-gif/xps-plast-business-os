resource "random_password" "db" {
  length  = 32
  special = false
}

resource "yandex_mdb_postgresql_cluster" "main" {
  name                = local.name
  environment         = var.env == "prod" ? "PRODUCTION" : "PRESTABLE"
  network_id          = yandex_vpc_network.main.id
  security_group_ids  = [yandex_vpc_security_group.db.id]
  deletion_protection = var.env == "prod"

  config {
    version = "16"
    resources {
      resource_preset_id = var.db_preset
      disk_type_id       = "network-ssd"
      disk_size          = var.db_disk_gb
    }
    # Автоматические копии кластера с PITR; время — UTC (04:00 МСК)
    backup_retain_period_days = var.backup_retention_days
    backup_window_start {
      hours   = 1
      minutes = 0
    }
    performance_diagnostics {
      enabled = true
    }
  }

  maintenance_window {
    type = "WEEKLY"
    day  = "SUN"
    hour = 2
  }

  host {
    zone      = var.zone
    subnet_id = yandex_vpc_subnet.db.id
  }
}

resource "yandex_mdb_postgresql_user" "app" {
  cluster_id = yandex_mdb_postgresql_cluster.main.id
  name       = "xps"
  password   = random_password.db.result
  conn_limit = 60
}

resource "yandex_mdb_postgresql_database" "app" {
  cluster_id = yandex_mdb_postgresql_cluster.main.id
  name       = "xps"
  owner      = yandex_mdb_postgresql_user.app.name
  lc_collate = "ru_RU.UTF-8"
  lc_type    = "ru_RU.UTF-8"
}
