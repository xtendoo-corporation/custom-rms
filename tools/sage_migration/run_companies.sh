#!/usr/bin/env bash
# Uso: [APPLY=1] ./run_companies.sh BD [SOCIEDADES.csv] [DETALLE_LOCAL.csv]
# Crea las sociedades de solo contabilidad (sin ventas ni compras). Sin APPLY=1 simula y hace rollback.
set -euo pipefail
DB=$1; SRC=${2:-$(dirname "$0")/mapeo/sociedades_solo_contabilidad.csv}; OUT=${3:-/tmp/a_companies.csv}
HERE=$(cd "$(dirname "$0")" && pwd)
CT=${ODOO_CT:-odoo_19-odoo-1}; D=/tmp/a_co_$$
docker exec "$CT" mkdir -p $D
docker cp "$SRC" "$CT:$D/soc.csv"
docker exec -i -e SAGE_SOCIEDADES=$D/soc.csv -e SAGE_OUT=$D/out.csv -e APPLY="${APPLY:-0}" \
  -e PYTHONPATH="${ODOO_EXTRA_PYTHONPATH:-}" "$CT" odoo shell -d "$DB" --no-http < "$HERE/companies.py" 2>&1 | grep -E '^(RESULT|COUNT|COMMITTED|ROLLBACK|DETAIL|Traceback)|^  File|^\w*Error' || true
docker cp "$CT:$D/out.csv" "$OUT" 2>/dev/null || echo "sin informe"
docker exec "$CT" rm -rf $D
