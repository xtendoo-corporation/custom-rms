#!/bin/bash
# Uso: ./run.sh <bd> <tarea> [apply|verify]   tareas: inmovilizado | landed | gastos | visa
# Simulación por defecto (rollback). Contenedor local odoo_19-odoo-1. SOLO LOCAL.
set -e
DB=$1; T=$2; MODE=${3:-sim}; D=$(dirname "$(readlink -f "$0")")
case $MODE in
  apply)  F=${T}_aplicar.py; ENVV="-e APPLY=1";;
  verify) F=${T}_verificar.py; ENVV="";;
  *)      F=${T}_aplicar.py; ENVV="";;
esac
docker exec -i $ENVV odoo_19-odoo-1 odoo shell -d "$DB" --no-http < "$D/$F" 2>&1 | grep -v -E ' INFO | WARNING |^  File|^    |Traceback|DeprecationWarning|intrastat_base'
