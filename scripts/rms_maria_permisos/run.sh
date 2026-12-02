#!/bin/bash
# Uso (ADDONS=/opt/odoo/auto/addons,/opt/odoo/custom/dua-addons,/tmp/rmsmods ./run.sh ... para módulos aún no enlazados):
# Uso: ./run.sh <bd> [sim|apply|verify]   (SOLO LOCAL; contenedor odoo_19-odoo-1). sim = rollback.
set -e
export ADDONS=${ADDONS:-/opt/odoo/auto/addons,/opt/odoo/custom/dua-addons,/tmp/rmsmods}
DB=$1; MODE=${2:-sim}; D=$(dirname "$(readlink -f "$0")")
case $MODE in
  guia)   F=recorrido_guia.py; ENVV="";;
  apply)  F=aplicar.py; ENVV="-e APPLY=1";;
  verify) F=verificar.py; ENVV="";;
  *)      F=aplicar.py; ENVV="";;
esac
docker exec -i $ENVV -e ADDONS="$ADDONS" odoo_19-odoo-1 odoo shell -d "$DB" --no-http ${ADDONS:+--addons-path=$ADDONS} < "$D/$F" 2>&1 | grep -E '^(OK|FAIL|CAMBIO|SIN CAMBIOS|RESUMEN|INFO)'
