#!/bin/bash
# Uso: ./run.sh <bd> [sim|apply|verify]   (SOLO LOCAL; contenedor odoo_19-odoo-1). sim = rollback.
set -e
DB=$1; MODE=${2:-sim}; D=$(dirname "$(readlink -f "$0")")
case $MODE in
  apply)  F=aplicar.py; ENVV="-e APPLY=1";;
  verify) F=verificar.py; ENVV="";;
  *)      F=aplicar.py; ENVV="";;
esac
docker exec -i $ENVV odoo_19-odoo-1 odoo shell -d "$DB" --no-http < "$D/$F" 2>&1 | grep -E '^(OK|FAIL|CAMBIO|SIN CAMBIOS|RESUMEN|INFO)'
