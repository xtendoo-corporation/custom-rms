#!/usr/bin/env bash
# Uso: [APPLY=1] ./run_company_data.sh BD [DATOS.csv] [DETALLE_LOCAL.csv]
# NIF y domicilio fiscal (y social, si difiere) de las 8 compañías. Sin APPLY=1 simula y hace rollback.
set -euo pipefail
DB=$1; SRC=${2:-${SAGE_MAPEO_DIR:-$HOME/Documentos/rms/sage/mapeo-local}/datos_sociedades.csv}; OUT=${3:-/tmp/a2_datos.csv}
HERE=$(cd "$(dirname "$0")" && pwd)
CT=${ODOO_CT:-odoo_19-odoo-1}; D=/tmp/a2_co_$$
docker exec "$CT" mkdir -p $D
docker cp "$SRC" "$CT:$D/datos.csv"
docker exec -i -e SAGE_DATOS=$D/datos.csv -e SAGE_OUT=$D/out.csv -e APPLY="${APPLY:-0}" \
  -e PYTHONPATH="${ODOO_EXTRA_PYTHONPATH:-}" "$CT" odoo shell -d "$DB" --no-http < "$HERE/company_data.py" 2>&1 | grep -E '^(RESULT|COUNT|COMMITTED|ROLLBACK|DETAIL|Traceback)|^  File|^\w*Error' || true
docker cp "$CT:$D/out.csv" "$OUT" 2>/dev/null || echo "sin informe"
docker exec "$CT" rm -rf $D
