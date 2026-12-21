# Развёртывание в Yandex Cloud

Схема по разделу 15 ТЗ: одна VM с Docker Compose (приложение, фоновые задачи, Redis, HTTPS), отдельный
Managed PostgreSQL в приватной подсети, Object Storage для резервных копий, Lockbox для секретов,
Container Registry для образов. Всё описано в `infra/terraform` — облако создаётся одной командой и так же
повторяется для тестового стенда.

```
Браузер / телефон ──HTTPS──▶ VM: Caddy (Let's Encrypt) → nginx (SPA) → Django API
                                 Celery worker + beat ◀─ Redis          │
Telegram ◀── уведомления ────────┘                                       ▼
                         Managed PostgreSQL 16 (приватная сеть, копии 30 дней, PITR)
Object Storage: ежедневные зашифрованные копии базы (30 дней, версии, шифрование KMS)
Lockbox: пароли и ключи · Container Registry: образы · снимки диска VM: 7 дней
```

## Что понадобится

- Облако и **два каталога**: `xps-prod` и `xps-staging` (тестовый стенд — копия production).
- Сервисный аккаунт с ролью `admin` на каталог и его авторизованный ключ (`yc iam key create ... -o key.json`) — им пользуется только Terraform.
- Terraform ≥ 1.6 с [зеркалом провайдеров Yandex Cloud](https://yandex.cloud/ru/docs/tutorials/infrastructure-management/terraform-quickstart#configure-provider).
- Домен, например `control.xps-plast.ru`, и доступ к его DNS.
- SSH-ключ для пользователя `deploy` (им же пользуется GitHub Actions).

Ориентир по ресурсам (уточняется после пилота): VM 2 vCPU / 4 ГБ / 40 ГБ SSD, PostgreSQL `s2.micro` (2 vCPU / 8 ГБ) 20 ГБ SSD.
Стоимость смотрите в [калькуляторе](https://yandex.cloud/ru/prices) — бюджет облака в ТЗ не утверждён.
Для экономии на стенде `staging` можно взять `db_preset = "b2.medium"` и VM 2 vCPU / 2 ГБ с `core_fraction`.

## 1. Создать инфраструктуру

```bash
cd infra/terraform
cp terraform.tfvars.example terraform.tfvars   # заполнить: каталог, домен, IP офиса для SSH, ключ
terraform init
terraform plan          # проверить список ресурсов
terraform apply
terraform output        # IP, реестр, адрес базы, bucket
```

Файл `terraform.tfstate` содержит пароли — храните его только у администратора (или в
[remote state в Object Storage](https://yandex.cloud/ru/docs/tutorials/infrastructure-management/terraform-state-storage)), не в Git.

Затем в DNS создайте **A-запись** домена на `public_ip`. Сертификат HTTPS выпустится сам при первом запуске.

## 2. Настроить GitHub

Repository → Settings → Environments → создать `staging` и `production`. Для `production` включить
**Required reviewers** — каждый выпуск в production подтверждает человек.

| Где | Имя | Значение |
| --- | --- | --- |
| Variables | `YC_REGISTRY` | `terraform output -raw registry` |
| Variables | `DEPLOY_HOST` | `terraform output -raw public_ip` |
| Variables | `DEPLOY_DOMAIN` | домен, например `control.xps-plast.ru` |
| Secrets | `YC_SA_JSON_KEY` | `terraform output -raw ci_sa_json_key` |
| Secrets | `DEPLOY_SSH_KEY` | приватная часть SSH-ключа `deploy` |

## 3. Выложить версию

Actions → **Deploy** → Run workflow → окружение. Workflow собирает три образа (backend, frontend, backup),
кладёт их в реестр с тегом коммита, копирует на VM `docker-compose.prod.yml`, `Caddyfile`, `deploy.sh` и
запускает `deploy.sh`. Скрипт берёт секреты из Lockbox, перезапускает контейнеры, применяет миграции и
ждёт ответа приложения. Откат — запустить Deploy на предыдущем коммите.

## 4. Первый запуск: организация и первый собственник

```bash
ssh deploy@<IP>
cd /opt/xps
docker compose -f docker-compose.prod.yml exec backend \
  python manage.py bootstrap --org "ООО «XPS-PLAST»" --username evgeny --first-name Евгений
```

Команда создаст роли, отделы, финансовые статьи и покажет временный пароль один раз. При первом входе
система попросит подключить приложение-аутентификатор (обязательно для собственников). Остальных
сотрудников собственник приглашает в «Настройки → Сотрудники». Перенос данных из прежнего учёта —
[data-import.md](data-import.md).

## Telegram и почта

- Бот: создать у [@BotFather](https://t.me/BotFather), токен и имя бота передать в Terraform
  (`telegram_bot_token`, `telegram_bot_username`) и сделать `terraform apply` — или добавить новую версию
  секрета в Lockbox вручную. Следующий Deploy сам зарегистрирует вебхук.
- Почта (приглашения и «Забыли пароль?»): [Yandex Cloud Postbox](https://yandex.cloud/ru/docs/postbox/) (SMTP).
  Нужны: подтверждённый домен-отправитель в Postbox, логин/пароль SMTP (`smtp_user`, `smtp_password` в Terraform
  или в секрете Lockbox) — как только они заданы, письма уходят по-настоящему. Без почты приглашение
  копируется вручную, а «Забыли пароль?» работает только через Telegram.
- «Забыли пароль?» отправляет ссылку в фоне через Celery — контейнер `worker` должен быть запущен.
  Срок ссылки — `PASSWORD_RESET_TIMEOUT_HOURS` (по умолчанию 24). Аварийно, с сервера:
  `python manage.py recover_access <логин> [--reset-mfa]`.

## Мониторинг

- `https://<домен>/healthz` — приложение и база отвечают. Подключите внешнюю проверку доступности
  (например, [Yandex Monitoring](https://yandex.cloud/ru/docs/monitoring/) + алерт по HTTP-проверке или любой uptime-сервис).
- `/readyz` (доступен только внутри VM: `docker compose -f docker-compose.prod.yml exec backend python -c "import urllib.request as u; print(u.urlopen('http://localhost:8000/readyz').read())"`)
  проверяет Redis, очередь событий (outbox) и **возраст последней резервной копии**; код 503, если копии нет дольше 26 часов.
- Managed PostgreSQL и VM: стандартные дашборды в консоли (CPU, диск, соединения). Рекомендуемые алерты:
  диск VM > 80 %, диск БД > 80 %, CPU БД > 80 % 15 минут.
- Включите [бюджетные уведомления](https://yandex.cloud/ru/docs/billing/operations/budgets) облака.
- Логи контейнеров: `docker compose -f docker-compose.prod.yml logs -f backend worker` (ротация 5 × 20 МБ).

## Безопасность (чек-лист)

- Открыты только 80/443; SSH — только с `admin_cidrs`. База без публичного адреса, доступ только от VM.
- Секреты в Lockbox; на VM — в `/opt/xps/.env` с правами 600, генерируется при каждом деплое.
- Соединение с базой `verify-full` по сертификату Yandex Cloud. HTTPS + HSTS, cookie `Secure`/`HttpOnly`,
  CSRF, ограничение попыток входа, Argon2id, MFA собственников, журнал аудита.
- Сервисные аккаунты с минимумом прав: VM — читать секрет и скачивать образы; CI — только загружать образы;
  backup — писать в bucket.
- Обновления ОС ставятся автоматически (unattended-upgrades). Зависимости приложения проверяет CI (задача `audit`).

## Обновление и обслуживание

| Действие | Как |
| --- | --- |
| Новая версия | Actions → Deploy |
| Изменить размер VM / БД | поменять переменные в `terraform.tfvars` → `terraform apply` |
| Поменять пароль/токен | новая версия секрета в Lockbox → Deploy |
| Окно обслуживания БД | воскресенье 05:00 МСК (`maintenance_window`) |
