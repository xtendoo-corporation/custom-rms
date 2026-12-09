#!/usr/bin/env bash
# Uso: [APPLY=1] [SAGE_BLOCK=...] ./run_partners.sh BD DIR_NORMALIZADO CALIDAD.xlsx MAPEO_FORMAS_PAGO.csv DIR_SALIDA
# SAGE_AVISOS=ruta|'' mapeo de avisos de Jorge (defecto $SAGE_MAPEO_DIR/mapeo_avisos_jorge.csv); sin APPLY=1 avisos_cambios.csv = cambios previstos (dry-run).
# SAGE_PAISES_NIF=ruta|'' país forzado por NIF (defecto $SAGE_MAPEO_DIR/paises_por_nif.csv).
# SAGE_REACTIVATE=1 reactiva contactos archivados emparejados (defecto 0: se enlazan y siguen archivados).
# Otros orígenes (sociedades solo contabilidad): SAGE_ORIGIN='MEYER SOUND ESPAÑA' SAGE_CIA=meyer SAGE_PLAN_FILE=<plan.csv>
#   [SAGE_PROV_FILE=<proveedores.csv>] SAGE_COMPANIES="" (sin propiedades comerciales; defecto 1,2,3) y CALIDAD='-' (calidad propia, builtin).
# Sin APPLY=1 simula y hace rollback. Requiere ODOO_EXTRA_PYTHONPATH=/tmp/b5libs (schwifty) si el contenedor no lo trae.
set -euo pipefail
DB=$1; NORM=$2; CAL=$3; TERMS=$4; OUTDIR=$5
HERE=$(cd "$(dirname "$0")" && pwd)
MAPEO_LOCAL=${SAGE_MAPEO_DIR:-$HOME/Documentos/rms/sage/mapeo-local}   # CSV con datos reales (NIF/domicilios): fuera de git
CT=${ODOO_CT:-odoo_19-odoo-1}; D=/tmp/b4_$$
PLANF=${SAGE_PLAN_FILE:-$NORM/uid234_Plan de cuentas RMS-ET-RJB 19.11.26-INFORME.csv}
PROVF=${SAGE_PROV_FILE-$NORM/uid235_Proveedores RMS-ET-RJB.csv}
docker exec "$CT" mkdir -p $D/out
docker cp "$PLANF" "$CT:$D/plan.csv"
[ -n "$PROVF" ] && docker cp "$PROVF" "$CT:$D/prov.csv"
[ "$CAL" != "-" ] && docker cp "$CAL" "$CT:$D/calidad.xlsx"
AVF=${SAGE_AVISOS-$MAPEO_LOCAL/mapeo_avisos_jorge.csv}   # decisiones de Jorge sobre los avisos; SAGE_AVISOS='' lo desactiva
[ -n "$AVF" ] && [ -f "$AVF" ] && docker cp "$AVF" "$CT:$D/avisos.csv"
[ -n "$TERMS" ] && [ "$TERMS" != "-" ] && docker cp "$TERMS" "$CT:$D/terms.csv"
PAF=${SAGE_PAISES_NIF-$MAPEO_LOCAL/paises_por_nif.csv}   # país forzado por NIF; SAGE_PAISES_NIF='' lo desactiva
[ -n "$PAF" ] && [ -f "$PAF" ] && docker cp "$PAF" "$CT:$D/paises.csv"
docker exec -i -e SAGE_PLAN=$D/plan.csv -e SAGE_PROV=$([ -n "$PROVF" ] && echo $D/prov.csv) \
  -e SAGE_CALIDAD=$([ "$CAL" != "-" ] && echo $D/calidad.xlsx) -e SAGE_TERMS=$([ -n "$TERMS" ] && [ "$TERMS" != "-" ] && echo $D/terms.csv) \
  -e SAGE_PAISES_NIF=$([ -n "$PAF" ] && [ -f "$PAF" ] && echo $D/paises.csv) -e SAGE_AVISOS=$([ -n "$AVF" ] && [ -f "$AVF" ] && echo $D/avisos.csv) -e SAGE_OUT=$D/out -e APPLY="${APPLY:-0}" -e SAGE_COMPANIES="${SAGE_COMPANIES-1,2,3}" \
  -e SAGE_ORIGIN="${SAGE_ORIGIN:-RMS-ET-RJB}" -e SAGE_CIA="${SAGE_CIA:-rmsetrjb}" \
  -e SAGE_REACTIVATE="${SAGE_REACTIVATE:-0}" -e SAGE_REF_FIELD="${SAGE_REF_FIELD-ref}" -e SAGE_REF_MODE="${SAGE_REF_MODE:-principal}" \
  ${SAGE_BLOCK+-e SAGE_BLOCK="$SAGE_BLOCK"} \
  -e PYTHONPATH="${ODOO_EXTRA_PYTHONPATH:-}" \
  "$CT" odoo shell -d "$DB" --no-http < "$HERE/partners.py" 2>&1 | grep -E '^(RESULT|COUNT|COMMITTED|ROLLBACK|DETAIL|Traceback)|^  File|^\w*Error' || true
mkdir -p "$OUTDIR"
docker cp "$CT:$D/out/." "$OUTDIR/" 2>/dev/null || echo "sin informes"
docker exec "$CT" rm -rf $D
