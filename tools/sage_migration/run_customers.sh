#!/usr/bin/env bash
# Uso: [APPLY=1] ./run_customers.sh BD PLAN_INFORME.csv "430003213[,otros]" [INFORME.csv]
# Crea los clientes de Sage con cartera que no existen en Odoo. Sin APPLY=1 simula (rollback). Idempotente.
set -euo pipefail
DB=$1; PLAN=$2; CODES=$3; OUT=${4:-/tmp/c_customers.csv}
HERE=$(cd "$(dirname "$0")" && pwd)
CT=${ODOO_CT:-odoo_19-odoo-1}; D=/tmp/c_cu_$$
docker exec "$CT" mkdir -p $D
docker cp "$PLAN" "$CT:$D/plan.csv"
docker exec -i -e SAGE_PLAN=$D/plan.csv -e SAGE_CUSTOMERS="$CODES" -e SAGE_OUT=$D/out.csv -e APPLY="${APPLY:-0}" \
  -e PYTHONPATH="${ODOO_EXTRA_PYTHONPATH:-}" "$CT" odoo shell -d "$DB" --no-http < "$HERE/customers.py" 2>&1 | grep -E '^(RESULT|COMMITTED|ROLLBACK|Traceback)|^  File|^\w*Error' || true
docker cp "$CT:$D/out.csv" "$OUT" 2>/dev/null || echo "sin informe"
docker exec "$CT" rm -rf $D
