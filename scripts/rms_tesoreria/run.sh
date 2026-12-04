#!/bin/bash
# Uso: DB=rms_jorge_tes ./run.sh script.py [VAR=valor ...]
# Ejecuta _lib.py + script en `odoo shell` del contenedor local odoo_19-odoo-1. Solo LOCAL (nunca prod).
D="$(cd "$(dirname "$0")" && pwd)"
docker exec -i odoo_19-odoo-1 python - < "$D/relink.py" 2>&1 | grep relink
S="$1"; shift
{ echo "import os"; for kv in "$@"; do k="${kv%%=*}"; v="${kv#*=}"; echo "os.environ['$k']='$v'"; done; cat "$D/_lib.py" "$S"; } | \
  docker exec -i odoo_19-odoo-1 odoo shell --no-http -d "${DB:-rms_jorge_tes}" --log-level=error 2>&1 | grep -v -E "DeprecationWarning|^\s*$|^  File|^    [a-zA-Z_]|^Traceback"
