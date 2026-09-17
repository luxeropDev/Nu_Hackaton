#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
backup_source="${1:?Укажите каталог резервной копии}"
[[ "${CONFIRM_RESTORE:-}" == "yes" ]] || { echo 'Восстановление заменяет данные. Установите CONFIRM_RESTORE=yes.'; exit 1; }
[[ -s "$backup_source/database.dump" && -s "$backup_source/media.tar.gz" ]]
docker compose stop frontend worker backend
docker compose exec -T postgres pg_restore --clean --if-exists --no-owner -U audioprotocol -d audioprotocol < "$backup_source/database.dump"
docker compose run --rm --no-deps -T --entrypoint sh backend -c 'find /data/media -mindepth 1 -delete && tar -xzf - -C /data' < "$backup_source/media.tar.gz"
docker compose start backend worker frontend
