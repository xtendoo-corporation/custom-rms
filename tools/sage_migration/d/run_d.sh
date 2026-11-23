#!/usr/bin/env bash
# Uso: [APPLY=1] ./run_d.sh BD {analytic|users|calendar|sepa|sii}  (SOLO LOCAL). Guarda el informe en $OUT (por defecto ./out)
set -euo pipefail
DB=$1; S=$2; HERE=$(cd "$(dirname "$0")" && pwd); CT=${ODOO_CT:-odoo_19-odoo-1}; IN=${D_INPUTS:?D_INPUTS=carpeta con los xlsx de entrada}
docker exec "$CT" rm -rf /tmp/d_in; docker exec "$CT" mkdir -p /tmp/d_in
for f in "$IN"/*.xlsx; do docker cp "$f" "$CT:/tmp/d_in/$(basename "$f")"; done
[ -n "${D_SEPA_CSV:-}" ] && docker cp "$D_SEPA_CSV" "$CT:/tmp/d_in/sepa.csv"
mkdir -p "${OUT:-out}"
cat "$HERE/d_common.py" "$HERE/d_$S.py" | docker exec -i -e APPLY="${APPLY:-0}" -e PYTHONPATH=/tmp/b5libs ${D_SEPA_CSV:+-e D_SEPA_CSV=/tmp/d_in/sepa.csv} "$CT" odoo shell -d "$DB" --no-http 2>&1 \
  | tee "${OUT:-out}/$S.log" | grep -E "^REPORT_JSON=|Traceback|Error" | sed 's/^REPORT_JSON=//' > "${OUT:-out}/$S.json" || true
tail -c 3000 "${OUT:-out}/$S.json"
