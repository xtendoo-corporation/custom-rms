#!/usr/bin/env bash
# Comparador con el asiento REAL de Sage. Uso: ./run_compare_real.sh BD ASIENTO.csv PLAN.csv INFORME_PREFIJO
#      Genera INFORME_PREFIJO.md y .csv (OPEN_DATE opcional: por defecto la fecha del asiento)
set -euo pipefail
DB=$1; AST=$2; PLAN=$3; OUT=$4
HERE=$(cd "$(dirname "$0")" && pwd)
CT=${ODOO_CT:-odoo_19-odoo-1}; D=/tmp/b7cr_$$
docker exec "$CT" mkdir -p $D
docker cp "$HERE/opening_common.py" "$CT:$D/"; docker cp "$AST" "$CT:$D/asiento.csv"; docker cp "$PLAN" "$CT:$D/plan.csv"
docker exec -i -e OPEN_LIB=$D -e OPEN_ASIENTO=$D/asiento.csv -e OPEN_PLAN=$D/plan.csv -e OPEN_OUT=$D/rep \
  -e OPEN_DATE="${OPEN_DATE:-}" -e PYTHONPATH="${ODOO_EXTRA_PYTHONPATH:-}" \
  "$CT" odoo shell -d "$DB" --no-http < "$HERE/compare_balances.py" 2>&1 | grep -E '^(RESULT|SECTION|Traceback)|^  File "/tmp|^\w*Error' || true
docker cp "$CT:$D/rep.md" "$OUT.md"; docker cp "$CT:$D/rep.csv" "$OUT.csv"
docker exec "$CT" rm -rf $D
