#!/usr/bin/env bash
# Importa proveedores/acreedores de los 6 orígenes (RMS-ET-RJB + 5 sociedades de solo contabilidad). Nada bloquea por dudas.
# Uso: [APPLY=1] ./run_partners_all.sh BD DIR_NORMALIZADO CALIDAD.xlsx MAPEO_FORMAS_PAGO.csv DIR_SALIDA
set -euo pipefail
DB=$1; NORM=$2; CAL=$3; TERMS=$4; OUT=$5
H=$(cd "$(dirname "$0")" && pwd)
export ODOO_EXTRA_PYTHONPATH=${ODOO_EXTRA_PYTHONPATH:-/tmp/b5libs}
P="$NORM/uid234_Plan de cuentas"
"$H/run_partners.sh" "$DB" "$NORM" "$CAL" "$TERMS" "$OUT/rmsetrjb"
run() { # etiqueta clave plan [ficha]
  if [ -n "${4:-}" ]; then SAGE_PROV_FILE="$4"; else SAGE_PROV_FILE=""; fi
  SAGE_COMPANIES="" SAGE_ORIGIN="$1" SAGE_CIA="$2" SAGE_PLAN_FILE="$3" SAGE_PROV_FILE="$SAGE_PROV_FILE" \
    "$H/run_partners.sh" "$DB" "$NORM" - - "$OUT/$2"; }
run "MEYER SOUND ESPAÑA" meyer "$P MEYER SOUND ESPAN_A 19.11.26-INFORME.csv"
run "EUROPE CHECK" echeck "$P EUROPE CHECK 19.11.26-INFORME.csv" "$NORM/uid235_Proveedores EUROPE CHECK.csv"
run "ESAMA" esama "$P ESAMA 19.11.26-INFORME.csv"
run "APLICACIONES TECNICAS ACUSTICAS" ata "$P APLICACIONES TECNICAS ACUSTICAS_S.L 19.11.26-INFORME.csv"
run "PYME COACHING" pyme "$P PYME COACHING 19.11.26-INFORME.csv"
