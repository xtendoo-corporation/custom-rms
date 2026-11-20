#!/usr/bin/env bash
# Uso: ./run_compare.sh BD BALANCE.csv CARTERA.csv INFORME_PREFIJO [BANCOS_CERT.csv]
#      Genera INFORME_PREFIJO.md y .csv. (OPEN_DATE, OPEN_COMPANIES opcionales)
set -euo pipefail
DB=$1; BAL=$2; CAR=$3; OUT=$4; BANC=${5:-}
HERE=$(cd "$(dirname "$0")" && pwd)
CT=${ODOO_CT:-odoo_19-odoo-1}; D=/tmp/b7c_$$
docker exec "$CT" mkdir -p $D
docker cp "$HERE/opening_common.py" "$CT:$D/"; docker cp "$BAL" "$CT:$D/balance.csv"; docker cp "$CAR" "$CT:$D/cartera.csv"
[ -n "$BANC" ] && docker cp "$BANC" "$CT:$D/bancos.csv"
docker exec -i -e OPEN_LIB=$D -e OPEN_BALANCE=$D/balance.csv -e OPEN_CARTERA=$D/cartera.csv -e OPEN_OUT=$D/rep \
  -e OPEN_BANCOS="${BANC:+$D/bancos.csv}" -e OPEN_DATE="${OPEN_DATE:-2027-01-01}" \
  -e OPEN_COMPANIES="${OPEN_COMPANIES:-1:rms,2:et,3:rjb}" -e PYTHONPATH="${ODOO_EXTRA_PYTHONPATH:-}" \
  "$CT" odoo shell -d "$DB" --no-http < "$HERE/compare_balances.py" 2>&1 | grep -E '^(RESULT|SECTION|Traceback)|^  File "/tmp|^\w*Error' || true
docker cp "$CT:$D/rep.md" "$OUT.md"; docker cp "$CT:$D/rep.csv" "$OUT.csv"
docker exec "$CT" rm -rf $D
