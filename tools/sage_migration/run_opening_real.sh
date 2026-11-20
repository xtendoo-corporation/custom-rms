#!/usr/bin/env bash
# Apertura desde el asiento REAL de Sage (listado ASIENTOS CONTABLES en CSV) + plan de cuentas INFORME.
# Uso: [APPLY=1] ./run_opening_real.sh BD ASIENTO.csv PLAN.csv [INFORME.csv] [SIN_EMPAREJAR.csv]
#      (OPEN_DATE opcional: por defecto la fecha del asiento; ODOO_EXTRA_PYTHONPATH=/tmp/b5libs)
set -euo pipefail
DB=$1; AST=$2; PLAN=$3; OUT=${4:-/tmp/sage_opening_report.csv}; UNM=${5:-/tmp/sage_opening_unmatched.csv}
HERE=$(cd "$(dirname "$0")" && pwd)
CT=${ODOO_CT:-odoo_19-odoo-1}; D=/tmp/b7r_$$
docker exec "$CT" mkdir -p $D
docker cp "$HERE/opening_common.py" "$CT:$D/"; docker cp "$AST" "$CT:$D/asiento.csv"; docker cp "$PLAN" "$CT:$D/plan.csv"
docker exec -i -e OPEN_LIB=$D -e OPEN_ASIENTO=$D/asiento.csv -e OPEN_PLAN=$D/plan.csv -e OPEN_REPORT=$D/report.csv \
  -e OPEN_UNMATCHED=$D/unmatched.csv -e APPLY="${APPLY:-0}" -e OPEN_MODE="${OPEN_MODE:-provisional}" \
  -e OPEN_DATE="${OPEN_DATE:-}" -e PYTHONPATH="${ODOO_EXTRA_PYTHONPATH:-}" \
  "$CT" odoo shell -d "$DB" --no-http < "$HERE/opening.py" 2>&1 | grep -E '^(RESULT|AGG|TOTALS|COMMITTED|ROLLBACK|DETAIL|Traceback)|^  File "/tmp|^\w*Error' || true
docker cp "$CT:$D/report.csv" "$OUT" 2>/dev/null || echo "sin informe"
docker cp "$CT:$D/unmatched.csv" "$UNM" 2>/dev/null || echo "sin lista de sin emparejar"
docker exec "$CT" rm -rf $D
