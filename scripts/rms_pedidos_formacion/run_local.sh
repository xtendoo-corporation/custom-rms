#!/bin/bash
# Uso: run_local.sh <BD> <MODE> [MEYER_PARTNER_ID]   (contenedor local odoo_19-odoo-1)
DB=$1; MODE=${2:-check}; M=$3
{ echo "MODE = '$MODE'"; [ -n "$M" ] && echo "MEYER_PARTNER_ID = $M"; cat "$(dirname "$0")/crear_pedidos.py"; } \
 | docker exec -i odoo_19-odoo-1 odoo shell --no-http -d "$DB" --log-level=error 2>/dev/null \
 | sed -n 's/.*@@JSON@@\(.*\)@@END@@.*/\1/p' | python3 -m json.tool --no-ensure-ascii
