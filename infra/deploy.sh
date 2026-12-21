#!/usr/bin/env bash
# Выкладка версии на VM: секреты из Lockbox → .env, свежие образы, перезапуск, проверка здоровья.
#   ./deploy.sh <tag>          — выложить версию (тег образа = git sha)
#   ./deploy.sh <tag> --seed   — первый запуск: ещё и создать организацию (спросит логин собственника)
set -euo pipefail
cd "$(dirname "$0")"
TAG="${1:?укажите тег образа}"
. ./config.env  # ENV_NAME DOMAIN LOCKBOX_SECRET_ID REGISTRY POSTGRES_HOST BACKUP_BUCKET (пишет cloud-init)

umask 077
{
  echo "# Сгенерировано deploy.sh $(date -Iseconds). Не редактировать: секреты — в Lockbox."
  echo "TAG=${TAG}"
  echo "REGISTRY=${REGISTRY}"
  echo "DOMAIN=${DOMAIN}"
  echo "DJANGO_DEBUG=0"
  echo "DJANGO_ALLOWED_HOSTS=${DOMAIN},localhost"
  echo "DJANGO_CSRF_TRUSTED_ORIGINS=https://${DOMAIN}"
  echo "APP_BASE_URL=https://${DOMAIN}"
  echo "MFA_REQUIRED_FOR_OWNERS=1"
  echo "POSTGRES_HOST=${POSTGRES_HOST}"
  echo "POSTGRES_PORT=6432"
  echo "POSTGRES_DB=xps"
  echo "POSTGRES_USER=xps"
  echo "POSTGRES_SSLMODE=verify-full"
  echo "POSTGRES_SSLROOTCERT=/certs/yandex-ca.pem"
  echo "REDIS_URL=redis://redis:6379/0"
  echo "BACKUP_BUCKET=${BACKUP_BUCKET}"
  echo "EMAIL_HOST=postbox.cloud.yandex.net"
  echo "EMAIL_PORT=587"
  yc lockbox payload get --id "$LOCKBOX_SECRET_ID" --format json \
    | python3 -c 'import json,sys
for e in json.load(sys.stdin)["entries"]:
    print("%s=%s" % (e["key"], e.get("text_value", "")))'
} > .env.new
mv .env.new .env

# SKIP_PULL=1 — образы уже собраны на этой VM (infra/build-on-server.sh)
[[ "${SKIP_PULL:-}" == 1 ]] || docker compose -f docker-compose.prod.yml pull --quiet
docker compose -f docker-compose.prod.yml up -d --remove-orphans

echo "Ждём, пока приложение ответит..."
for _ in $(seq 1 30); do
  if docker compose -f docker-compose.prod.yml exec -T backend python -c \
    "import urllib.request; urllib.request.urlopen('http://localhost:8000/healthz', timeout=5)" 2>/dev/null; then
    ok=1; break
  fi
  sleep 5
done
[[ "${ok:-}" == 1 ]] || { echo "Приложение не ответило за 150 с"; docker compose -f docker-compose.prod.yml logs --tail 80 backend; exit 1; }

# Вебхук Telegram (если токен задан в Lockbox)
. <(grep -E '^(TELEGRAM_BOT_TOKEN|TELEGRAM_WEBHOOK_SECRET)=' .env)
if [[ -n "${TELEGRAM_BOT_TOKEN:-}" ]]; then
  curl -fsS "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/setWebhook" \
    --data-urlencode "url=https://${DOMAIN}/api/v1/telegram/webhook/${TELEGRAM_WEBHOOK_SECRET}/" >/dev/null \
    && echo "Telegram: вебхук обновлён" || echo "Telegram: не удалось обновить вебхук (приложение работает)"
fi

if [[ "${2:-}" == "--seed" ]]; then
  read -rp "Название организации: " ORG
  read -rp "Логин первого собственника: " OWNER
  docker compose -f docker-compose.prod.yml exec -T backend python manage.py bootstrap --org "$ORG" --username "$OWNER"
fi

docker image prune -f >/dev/null
echo "Готово: https://${DOMAIN} (версия ${TAG})"
