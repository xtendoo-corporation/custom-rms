#!/bin/bash
# Uso: ./run.sh <bd> [apply|verify]   (contenedor local odoo_19-odoo-1)
set -e
DB=$1; MODE=${2:-sim}; D=$(dirname "$(readlink -f "$0")")
docker cp "$D/porcentajes_inmovilizado.csv" odoo_19-odoo-1:/tmp/porcentajes_inmovilizado.csv
case $MODE in
  apply)  SCRIPT=aplicar.py; ENVV="-e APPLY=1";;
  verify) SCRIPT=verificar.py; ENVV="";;
  *)      SCRIPT=aplicar.py; ENVV="";;
esac
docker exec -i $ENVV odoo_19-odoo-1 odoo shell -d "$DB" --no-http < "$D/$SCRIPT" 2>&1 | grep -v -E ' INFO | WARNING |^  File|^    |Traceback|DeprecationWarning|intrastat_base'
