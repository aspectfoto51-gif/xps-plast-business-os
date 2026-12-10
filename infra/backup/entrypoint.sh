#!/usr/bin/env bash
# Расписание: BACKUP_CRON (по умолчанию каждый день в 03:30 МСК). "once" — одна копия и выход.
set -euo pipefail
if [[ "${1:-}" == "once" ]]; then exec backup.sh; fi
if [[ "${1:-}" == "restore" ]]; then shift; exec restore.sh "$@"; fi
echo "${BACKUP_CRON:-30 3 * * *} /usr/local/bin/backup.sh >> /proc/1/fd/1 2>&1" > /etc/crontabs/root
echo "backup: расписание «${BACKUP_CRON:-30 3 * * *}», bucket: ${BACKUP_BUCKET:-локальный том /backups}"
exec crond -f -l 8
