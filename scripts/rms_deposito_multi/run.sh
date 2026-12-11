#!/bin/bash
# Uso: ./run.sh <aplicar|permisos|rollback> <contenedor_odoo> <bd>   (APPLY=1 para aplicar; sin él, simulación)
# Ejemplo (SOLO tras el OK del orquestador): APPLY=1 ./run.sh aplicar odoo_19-odoo-1 rms_contabilidad
cd "$(dirname "$0")"
case "$1" in aplicar) F=aplicar.py;; permisos) F=permisos_deposito.py;; rollback) F=rollback.py;; *) echo uso; exit 1;; esac
docker exec -i -e APPLY -e CLIENTES -e SOCIEDADES -e LOGINS -e PERMISOS "$2" odoo shell -d "$3" --no-http --max-cron-threads=0 < "$F"
