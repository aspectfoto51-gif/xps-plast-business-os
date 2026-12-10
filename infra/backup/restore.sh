#!/usr/bin/env bash
# Восстановление копии в ОТДЕЛЬНУЮ базу (стенд проверки, AC-08) или в production после аварии.
#   restore.sh latest            — последняя копия из bucket
#   restore.sh db/xps-....enc    — конкретная копия из bucket
#   restore.sh /backups/xps-...  — локальный файл
# Цель задаётся TARGET_HOST/TARGET_PORT/TARGET_DB/TARGET_USER/TARGET_PASSWORD (по умолчанию — POSTGRES_*).
set -euo pipefail
src="${1:?укажите latest, ключ в bucket или путь к файлу}"
: "${BACKUP_PASSPHRASE:?}"
ENDPOINT="${S3_ENDPOINT:-https://storage.yandexcloud.net}"
T_HOST="${TARGET_HOST:-$POSTGRES_HOST}" T_PORT="${TARGET_PORT:-${POSTGRES_PORT:-5432}}"
T_DB="${TARGET_DB:-$POSTGRES_DB}" T_USER="${TARGET_USER:-$POSTGRES_USER}"
export PGPASSWORD="${TARGET_PASSWORD:-$POSTGRES_PASSWORD}" PGSSLMODE="${POSTGRES_SSLMODE:-prefer}"
[[ -n "${POSTGRES_SSLROOTCERT:-}" ]] && export PGSSLROOTCERT="$POSTGRES_SSLROOTCERT"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

if [[ -f "$src" ]]; then
  cp "$src" "$tmp/backup.enc"
else
  [[ "$src" == "latest" ]] && {
    aws --endpoint-url="$ENDPOINT" s3 cp --only-show-errors "s3://${BACKUP_BUCKET}/db/LATEST.json" "$tmp/latest.json"
    src=$(sed -E 's/.*"file": "([^"]+)".*/\1/' "$tmp/latest.json")
  }
  aws --endpoint-url="$ENDPOINT" s3 cp --only-show-errors "s3://${BACKUP_BUCKET}/${src}" "$tmp/backup.enc"
fi
echo "restore: копия ${src} → ${T_USER}@${T_HOST}:${T_PORT}/${T_DB}"
if [[ "${CONFIRM:-}" != "yes" ]]; then
  echo "restore: данные в базе ${T_DB} будут ЗАМЕНЕНЫ. Повторите с CONFIRM=yes."; exit 2
fi
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:BACKUP_PASSPHRASE -in "$tmp/backup.enc" -out "$tmp/backup.dump"
pg_restore --list "$tmp/backup.dump" > /dev/null  # проверка целостности архива
pg_restore -h "$T_HOST" -p "$T_PORT" -U "$T_USER" -d "$T_DB" --clean --if-exists --no-owner --no-privileges \
  --single-transaction "$tmp/backup.dump"
echo "restore: готово. Дальше: docker compose run --rm backend python manage.py check_restore"
