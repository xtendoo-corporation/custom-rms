#!/usr/bin/env bash
# Uso: [APPLY=1] ./run_assets.sh BD INVENTARIO.csv "1:rms,2:et,3:rjb" [INFORME.csv] [SALDOS.csv]
# Sin APPLY=1 simula (rollback). Corte: ASSETS_CUTOFF (defecto 2026-12-31). Libs: ODOO_EXTRA_PYTHONPATH=/tmp/b5libs
set -euo pipefail
DB=$1; CSV=$2; COMP=$3; OUT=${4:-/tmp/sage_assets_report.csv}; SAL=${5:-}
HERE=$(cd "$(dirname "$0")" && pwd)
CT=${ODOO_CT:-odoo_19-odoo-1}; D=/tmp/b8_$$
docker exec "$CT" mkdir -p $D
docker cp "$CSV" "$CT:$D/inv.csv"
SALENV=""; [ -n "$SAL" ] && { docker cp "$SAL" "$CT:$D/saldos.csv"; SALENV=$D/saldos.csv; }
docker exec -i -e ASSETS_CSV=$D/inv.csv -e ASSETS_COMPANIES="$COMP" -e ASSETS_REPORT=$D/report.csv \
  -e ASSETS_SALDOS="$SALENV" -e ASSETS_CUTOFF="${ASSETS_CUTOFF:-2026-12-31}" -e APPLY="${APPLY:-0}" -e ASSETS_USE_ARCHIVED="${ASSETS_USE_ARCHIVED:-0}" \
  -e PYTHONPATH="${ODOO_EXTRA_PYTHONPATH:-}" "$CT" odoo shell -d "$DB" --no-http < "$HERE/assets.py" 2>&1 \
  | grep -vE "^[0-9-]+ [0-9:,]+ [0-9]+ (INFO|WARNING)" | tail -${TAILN:-40} || true
docker cp "$CT:$D/report.csv" "$OUT" 2>/dev/null || echo "sin informe"
docker exec "$CT" rm -rf $D
