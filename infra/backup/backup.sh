#!/usr/bin/env bash
# Логическая копия PostgreSQL → AES-256 (пароль BACKUP_PASSPHRASE из Lockbox) → Object Storage.
# Без BACKUP_BUCKET копия кладётся в том /backups (эконом-вариант с базой на той же VM).
set -euo pipefail
: "${POSTGRES_HOST:?}" "${POSTGRES_DB:?}" "${POSTGRES_USER:?}" "${POSTGRES_PASSWORD:?}" "${BACKUP_PASSPHRASE:?}"
export PGPASSWORD="$POSTGRES_PASSWORD" PGSSLMODE="${POSTGRES_SSLMODE:-prefer}"
[[ -n "${POSTGRES_SSLROOTCERT:-}" ]] && export PGSSLROOTCERT="$POSTGRES_SSLROOTCERT"
ENDPOINT="${S3_ENDPOINT:-https://storage.yandexcloud.net}"
ts=$(date -u +%Y%m%dT%H%M%SZ)
name="xps-${ts}.dump.enc"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

echo "$(date -Iseconds) backup: начало ${name}"
pg_dump -h "$POSTGRES_HOST" -p "${POSTGRES_PORT:-5432}" -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  --format=custom --no-owner --no-privileges \
  | openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -pass env:BACKUP_PASSPHRASE -out "$tmp/$name"
size=$(stat -c %s "$tmp/$name")
sha=$(sha256sum "$tmp/$name" | cut -d' ' -f1)
if (( size < 1024 )); then echo "backup: файл подозрительно мал (${size} байт)"; exit 1; fi

if [[ -n "${BACKUP_BUCKET:-}" ]]; then
  aws --endpoint-url="$ENDPOINT" s3 cp --only-show-errors "$tmp/$name" "s3://${BACKUP_BUCKET}/db/${name}"
  echo "{\"file\": \"db/${name}\", \"sha256\": \"${sha}\", \"bytes\": ${size}}" > "$tmp/LATEST.json"
  aws --endpoint-url="$ENDPOINT" s3 cp --only-show-errors "$tmp/LATEST.json" "s3://${BACKUP_BUCKET}/db/LATEST.json"
  where="s3://${BACKUP_BUCKET}/db/${name}"
else
  mkdir -p /backups && cp "$tmp/$name" "/backups/$name"
  find /backups -name 'xps-*.dump.enc' -mtime "+${BACKUP_RETENTION_DAYS:-30}" -delete
  where="/backups/${name}"
fi
# отметка для /readyz: приложение видит, когда была последняя удачная копия
if [[ -d /status ]]; then date -u +%Y-%m-%dT%H:%M:%SZ > /status/last_backup; fi
echo "$(date -Iseconds) backup: готово ${where} (${size} байт, sha256 ${sha})"
