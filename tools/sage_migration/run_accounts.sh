#!/usr/bin/env bash
# Uso: [APPLY=1] [SAGE_CODE_MODE=sage|l10n] ./run_accounts.sh BD CSV_PLAN "1:rms,2:et,3:rjb" [DETALLE_LOCAL.csv]
# Para solo-mapeo de otras sociedades: SAGE_MAP_ONLY=1 SAGE_LABEL=esama ./run_accounts.sh BD CSV "" detalle.csv
set -euo pipefail
DB=$1; CSV=$2; COMP=$3; OUT=${4:-/tmp/sage_accounts_report.csv}
HERE=$(cd "$(dirname "$0")" && pwd)
CT=${ODOO_CT:-odoo_19-odoo-1}; D=/tmp/b3_$$
docker exec "$CT" mkdir -p $D
docker cp "$CSV" "$CT:$D/plan.csv"
docker cp "$HERE/mapping/account_types.csv" "$CT:$D/account_types.csv"
docker exec -i -e SAGE_CSV=$D/plan.csv -e SAGE_MAPPING=$D/account_types.csv -e SAGE_COMPANIES="$COMP" \
  -e SAGE_REPORT=$D/report.csv -e APPLY="${APPLY:-0}" -e SAGE_CODE_MODE="${SAGE_CODE_MODE:-sage}" \
  -e SAGE_TERCEROS="${SAGE_TERCEROS:-common}" -e SAGE_NAMES="${SAGE_NAMES:-sage}" -e SAGE_IVA="${SAGE_IVA:-base}" \
  -e PYTHONPATH="${ODOO_EXTRA_PYTHONPATH:-}" -e SAGE_MAP_ONLY="${SAGE_MAP_ONLY:-0}" -e SAGE_LABEL="${SAGE_LABEL:-x}" \
  "$CT" odoo shell -d "$DB" --no-http < "$HERE/accounts.py" 2>&1 | grep -E '^(RESULT|MAP|COMMITTED|ROLLBACK|DETAIL|Traceback|.*Error)|^  File|^\w+Error' || true
docker cp "$CT:$D/report.csv" "$OUT" 2>/dev/null || echo "sin informe"
docker exec "$CT" rm -rf $D
