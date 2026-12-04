#!/bin/bash
# Ayuda: ejecuta un script contra un contenedor Odoo ya en marcha. Uso: run.sh <contenedor> <bd> aplicar|verificar [VAR=val ...]
# (por defecto SIMULACIÓN; APPLY=1 solo con OK de Dani). Ej.: APPLY=1 USERS=sandra@rmsproaudio.com ./run.sh rms-odoo-1 rms aplicar
CT=$1; DB=$2; S=$3
docker exec -i -e APPLY -e REVERT -e STOCK -e USERS -e USER -e ODOO_CLONE "$CT" odoo shell -d "$DB" --no-http < "$(dirname "$0")/$S.py"
