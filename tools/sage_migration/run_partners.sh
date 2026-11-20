#!/usr/bin/env bash
# Uso: [APPLY=1] [SAGE_BLOCK=...] ./run_partners.sh BD DIR_NORMALIZADO CALIDAD.xlsx MAPEO_FORMAS_PAGO.csv DIR_SALIDA
# SAGE_FP_APPLY=1 asigna las posiciones fiscales por Tipo iva (defecto 0: solo propuesta en posiciones_fiscales_propuesta.csv).
# SAGE_REACTIVATE=1 reactiva contactos archivados emparejados (defecto 0: se enlazan y siguen archivados).
# Sin APPLY=1 simula y hace rollback. Requiere ODOO_EXTRA_PYTHONPATH=/tmp/b5libs (schwifty) si el contenedor no lo trae.
set -euo pipefail
DB=$1; NORM=$2; CAL=$3; TERMS=$4; OUTDIR=$5
HERE=$(cd "$(dirname "$0")" && pwd)
CT=${ODOO_CT:-odoo_19-odoo-1}; D=/tmp/b4_$$
docker exec "$CT" mkdir -p $D/out
docker cp "$NORM/uid234_Plan de cuentas RMS-ET-RJB 19.11.26-INFORME.csv" "$CT:$D/plan.csv"
docker cp "$NORM/uid235_Proveedores RMS-ET-RJB.csv" "$CT:$D/prov.csv"
docker cp "$CAL" "$CT:$D/calidad.xlsx"
docker cp "$TERMS" "$CT:$D/terms.csv"
docker cp "$HERE/mapping/tipo_iva_posicion_fiscal.csv" "$CT:$D/fp_map.csv"
docker exec -i -e SAGE_PLAN=$D/plan.csv -e SAGE_PROV=$D/prov.csv -e SAGE_CALIDAD=$D/calidad.xlsx -e SAGE_TERMS=$D/terms.csv \
  -e SAGE_FP_MAP=$D/fp_map.csv -e SAGE_FP_APPLY="${SAGE_FP_APPLY:-0}" -e SAGE_OUT=$D/out -e APPLY="${APPLY:-0}" -e SAGE_COMPANIES="${SAGE_COMPANIES:-1,2,3}" \
  -e SAGE_REACTIVATE="${SAGE_REACTIVATE:-0}" -e SAGE_REF_FIELD="${SAGE_REF_FIELD-ref}" -e SAGE_REF_MODE="${SAGE_REF_MODE:-principal}" \
  ${SAGE_BLOCK+-e SAGE_BLOCK="$SAGE_BLOCK"} \
  -e PYTHONPATH="${ODOO_EXTRA_PYTHONPATH:-}" \
  "$CT" odoo shell -d "$DB" --no-http < "$HERE/partners.py" 2>&1 | grep -E '^(RESULT|COUNT|COMMITTED|ROLLBACK|DETAIL|Traceback)|^  File|^\w*Error' || true
mkdir -p "$OUTDIR"
docker cp "$CT:$D/out/." "$OUTDIR/" 2>/dev/null || echo "sin informes"
docker exec "$CT" rm -rf $D
