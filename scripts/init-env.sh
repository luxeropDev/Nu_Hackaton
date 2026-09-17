#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ -f .env ]]; then echo '.env уже существует; файл не изменён.'; exit 0; fi
umask 077
python3 - <<'PY'
from pathlib import Path
import secrets
source=Path('.env.example').read_text()
for key in ('POSTGRES_PASSWORD','ADMIN_PASSWORD','DEMO_PASSWORD'):
    source=source.replace(key+'=\n',key+'='+secrets.token_hex(20)+'\n')
Path('.env').write_text(source)
PY
echo '.env создан со случайными паролями. Посмотрите ADMIN_PASSWORD и DEMO_PASSWORD локально.'
