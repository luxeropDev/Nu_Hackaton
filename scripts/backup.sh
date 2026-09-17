#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
backup_target="${1:-backups/$(date -u +%Y%m%dT%H%M%SZ)}"
mkdir -p "$backup_target"
# Pause writes for a consistent DB + media snapshot. Run in a maintenance window.
trap 'docker compose start backend worker frontend >/dev/null' EXIT
docker compose stop frontend worker backend
docker compose exec -T postgres pg_dump -U audioprotocol -d audioprotocol -Fc > "$backup_target/database.dump"
docker compose run --rm --no-deps -T --entrypoint tar backend -czf - -C /data media > "$backup_target/media.tar.gz"
echo "Резервная копия: $backup_target. Перенесите в зашифрованное внешнее хранилище."
