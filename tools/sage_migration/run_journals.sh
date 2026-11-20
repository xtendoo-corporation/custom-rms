#!/usr/bin/env bash
# Uso: [APPLY=1] ./run_journals.sh BD DIR_MAPEO   (DIR_MAPEO con mapeo_series.csv). Sin APPLY=1 simula (rollback).
set -euo pipefail
DB=$1; MAP=$2; HERE=$(cd "$(dirname "$0")" && pwd)
CT=${ODOO_CT:-odoo_19-odoo-1}; D=/tmp/b5j_$$
docker exec "$CT" mkdir -p $D
docker cp "$MAP/mapeo_series.csv" "$CT:$D/"
docker exec -i -e MAP_DIR=$D -e APPLY="${APPLY:-0}" -e COMPANIES="${COMPANIES:-}" -e PYTHONPATH="${ODOO_EXTRA_PYTHONPATH:-}" \
  "$CT" odoo shell -d "$DB" --no-http < "$HERE/journals.py" 2>&1 | grep -vE "^[0-9-]+ [0-9:,]+ [0-9]+ (INFO|WARNING)" | tail -${TAILN:-15} || true
docker exec "$CT" rm -rf $D
