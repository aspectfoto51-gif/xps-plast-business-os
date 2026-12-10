locals {
  name = "xps-${var.env}"
}

resource "yandex_vpc_network" "main" {
  name = local.name
}

resource "yandex_vpc_subnet" "app" {
  name           = "${local.name}-app"
  zone           = var.zone
  network_id     = yandex_vpc_network.main.id
  v4_cidr_blocks = ["10.10.1.0/24"]
}

# База — в отдельной приватной подсети без публичных адресов
resource "yandex_vpc_subnet" "db" {
  name           = "${local.name}-db"
  zone           = var.zone
  network_id     = yandex_vpc_network.main.id
  v4_cidr_blocks = ["10.10.2.0/24"]
}

resource "yandex_vpc_security_group" "app" {
  name       = "${local.name}-app"
  network_id = yandex_vpc_network.main.id

  ingress {
    description    = "HTTPS"
    protocol       = "TCP"
    port           = 443
    v4_cidr_blocks = ["0.0.0.0/0"]
  }
  ingress {
    description    = "HTTP (выпуск сертификата Let's Encrypt и редирект на HTTPS)"
    protocol       = "TCP"
    port           = 80
    v4_cidr_blocks = ["0.0.0.0/0"]
  }
  dynamic "ingress" {
    for_each = length(var.admin_cidrs) > 0 ? [1] : []
    content {
      description    = "SSH только с адресов администратора"
      protocol       = "TCP"
      port           = 22
      v4_cidr_blocks = var.admin_cidrs
    }
  }
  egress {
    description    = "Исходящие: обновления, Telegram, реестр, Object Storage"
    protocol       = "ANY"
    from_port      = 0
    to_port        = 65535
    v4_cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "yandex_vpc_security_group" "db" {
  name       = "${local.name}-db"
  network_id = yandex_vpc_network.main.id

  ingress {
    description       = "PostgreSQL только от приложения"
    protocol          = "TCP"
    port              = 6432
    security_group_id = yandex_vpc_security_group.app.id
  }
}
