#!/usr/bin/env bash
# Uso: [APPLY=1] ./run_banks.sh BD BANCOS.csv [SUBCUENTAS.csv]   (bancos propios; subcuentas = cia,iban4,divisa,subcuenta)
set -euo pipefail
DB=$1; CSV=$2; PAR=${3:-}; HERE=$(cd "$(dirname "$0")" && pwd)
CT=${ODOO_CT:-odoo_19-odoo-1}; D=/tmp/b6_$$
docker exec "$CT" mkdir -p $D
docker cp "$CSV" "$CT:$D/bancos.csv"; [ -n "$PAR" ] && docker cp "$PAR" "$CT:$D/subcuentas.csv"
docker exec -i -e BANKS_CSV=$D/bancos.csv -e BANKS_PARAMS=$D/subcuentas.csv -e APPLY="${APPLY:-0}" -e PYTHONPATH="${ODOO_EXTRA_PYTHONPATH:-}" \
  "$CT" odoo shell -d "$DB" --no-http < "$HERE/banks.py" 2>&1 | grep -vE "^[0-9-]+ [0-9:,]+ [0-9]+ (INFO|WARNING)" | tail -${TAILN:-25} || true
docker exec "$CT" rm -rf $D
