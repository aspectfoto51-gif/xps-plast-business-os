variable "sa_key_file" {
  description = "Путь к авторизованному ключу сервисного аккаунта, от имени которого создаются ресурсы (роль admin на каталог)"
  type        = string
}

variable "cloud_id" {
  type = string
}

variable "folder_id" {
  description = "Каталог Yandex Cloud. Для prod и staging — разные каталоги."
  type        = string
}

variable "env" {
  description = "prod или staging"
  type        = string
  default     = "prod"
  validation {
    condition     = contains(["prod", "staging"], var.env)
    error_message = "env: prod или staging."
  }
}

variable "zone" {
  type    = string
  default = "ru-central1-a"
}

variable "domain" {
  description = "Домен приложения, например control.xps-plast.ru. A-запись направить на внешний IP из outputs."
  type        = string
}

variable "admin_cidrs" {
  description = "Адреса, с которых разрешён SSH (офис/VPN). Пустой список — SSH закрыт."
  type        = list(string)
  default     = []
}

variable "ssh_public_key" {
  description = "Публичный SSH-ключ пользователя deploy (для GitHub Actions и администратора)"
  type        = string
}

variable "vm_cores" {
  type    = number
  default = 2
}

variable "vm_memory_gb" {
  type    = number
  default = 4
}

variable "vm_disk_gb" {
  type    = number
  default = 40
}

variable "db_preset" {
  description = "Класс хоста Managed PostgreSQL. s2.micro — 2 vCPU, 8 ГБ."
  type        = string
  default     = "s2.micro"
}

variable "db_disk_gb" {
  type    = number
  default = 20
}

variable "backup_retention_days" {
  description = "Срок хранения резервных копий (ТЗ: 30 дней)"
  type        = number
  default     = 30
}

variable "telegram_bot_token" {
  description = "Токен бота от @BotFather (можно оставить пустым и добавить позже в Lockbox)"
  type        = string
  default     = ""
  sensitive   = true
}

variable "telegram_bot_username" {
  type    = string
  default = ""
}

variable "smtp_user" {
  description = "Логин SMTP (Yandex Cloud Postbox) для писем-приглашений; пусто — ссылки копируются вручную"
  type        = string
  default     = ""
}

variable "smtp_password" {
  type      = string
  default   = ""
  sensitive = true
}
