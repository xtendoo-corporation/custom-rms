#!/usr/bin/env bash
# Uso: [APPLY=1] [OPEN_MODE=provisional|ajuste] ./run_opening.sh BD BALANCE.csv CARTERA.csv [INFORME.csv]
#      (OPEN_DATE, OPEN_COMPANIES opcionales; ODOO_EXTRA_PYTHONPATH=/tmp/b5libs)
set -euo pipefail
DB=$1; BAL=$2; CAR=$3; OUT=${4:-/tmp/sage_opening_report.csv}
HERE=$(cd "$(dirname "$0")" && pwd)
CT=${ODOO_CT:-odoo_19-odoo-1}; D=/tmp/b7_$$
docker exec "$CT" mkdir -p $D
docker cp "$HERE/opening_common.py" "$CT:$D/"; docker cp "$BAL" "$CT:$D/balance.csv"; docker cp "$CAR" "$CT:$D/cartera.csv"
docker exec -i -e OPEN_LIB=$D -e OPEN_BALANCE=$D/balance.csv -e OPEN_CARTERA=$D/cartera.csv -e OPEN_REPORT=$D/report.csv \
  -e APPLY="${APPLY:-0}" -e OPEN_MODE="${OPEN_MODE:-provisional}" -e OPEN_DATE="${OPEN_DATE:-2027-01-01}" \
  -e OPEN_COMPANIES="${OPEN_COMPANIES:-1:rms,2:et,3:rjb}" -e PYTHONPATH="${ODOO_EXTRA_PYTHONPATH:-}" \
  "$CT" odoo shell -d "$DB" --no-http < "$HERE/opening.py" 2>&1 | grep -E '^(RESULT|TOTALS|COMMITTED|ROLLBACK|DETAIL|Traceback)|^  File "/tmp|^\w*Error' || true
docker cp "$CT:$D/report.csv" "$OUT" 2>/dev/null || echo "sin informe"
docker exec "$CT" rm -rf $D
