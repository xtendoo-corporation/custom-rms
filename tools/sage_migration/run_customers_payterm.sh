#!/usr/bin/env bash
# Uso: [APPLY=1] ./run_customers_payterm.sh BD PLAN_RMS-ET-RJB-INFORME.csv [SALIDA.csv]
# Rellena el plazo 'Transferencia' de los clientes con forma JN/JP/RE y SIN plazo. Dry-run por defecto. NO está en run_all.sh (decisión: los clientes
# ya importados no se tocan salvo esto). Requiere que payment_terms haya creado sage_mig.rmsetrjb_payterm_transferencia.
set -euo pipefail
DB=$1; PLAN=$2; OUTF=${3:-./clientes_plazo_transferencia.csv}; HERE=$(cd "$(dirname "$0")" && pwd)
CT=${ODOO_CT:-odoo_19-odoo-1}; D=/tmp/cpt_$$
docker exec "$CT" mkdir -p $D; docker cp "$PLAN" "$CT:$D/plan.csv"
docker exec -i -e SAGE_PLAN=$D/plan.csv -e SAGE_OUT=$D/out.csv -e APPLY="${APPLY:-0}" -e PYTHONPATH="${ODOO_EXTRA_PYTHONPATH:-}" \
  "$CT" odoo shell -d "$DB" --no-http < "$HERE/customers_payterm.py" 2>&1 | grep -E "^(RESULT|COMMITTED|ROLLBACK|FAIL|Traceback|.*Error)" || true
docker cp "$CT:$D/out.csv" "$OUTF" 2>/dev/null || true
docker exec "$CT" rm -rf $D
