#!/usr/bin/env bash
# Uso: [APPLY=1] ./run_loan.sh BD CUADRO.csv COMPANY_ID CAPITAL_PENDIENTE [INFORME.csv]
# Variables: LOAN_KEY, LOAN_NAME, LOAN_ACC_CP/LP/INT/BANK (defecto hipoteca ET: 520000008/170000008/662300003/572000003)
set -euo pipefail
DB=$1; CSV=$2; CID=$3; PEND=$4; OUT=${5:-/tmp/loan_report.csv}
HERE=$(cd "$(dirname "$0")" && pwd); CT=${ODOO_CT:-odoo_19-odoo-1}; D=/tmp/loan_$$
docker exec "$CT" mkdir -p $D; docker cp "$CSV" "$CT:$D/cuadro.csv"
docker exec -i -e LOAN_CSV=$D/cuadro.csv -e LOAN_COMPANY=$CID -e LOAN_PENDING=$PEND -e LOAN_REPORT=$D/report.csv -e APPLY="${APPLY:-0}" \
  -e LOAN_KEY="${LOAN_KEY:-hip_juventud9}" -e LOAN_NAME="${LOAN_NAME:-Hipoteca C/Juventud 9}" \
  -e LOAN_ACC_CP="${LOAN_ACC_CP:-520000008}" -e LOAN_ACC_LP="${LOAN_ACC_LP:-170000008}" \
  -e LOAN_ACC_INT="${LOAN_ACC_INT:-662300003}" -e LOAN_ACC_BANK="${LOAN_ACC_BANK:-572000003}" \
  -e PYTHONPATH="${ODOO_EXTRA_PYTHONPATH:-}" "$CT" odoo shell -d "$DB" --no-http < "$HERE/loan_schedule.py" 2>&1 \
  | grep -E '^(RESULT|CTRL|COMMITTED|ROLLBACK|Traceback)|^  File "<string>"|^\w*Error' || true
docker cp "$CT:$D/report.csv" "$OUT" 2>/dev/null || echo "sin informe"; docker exec "$CT" rm -rf $D
