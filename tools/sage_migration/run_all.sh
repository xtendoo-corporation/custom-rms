#!/usr/bin/env bash
# ENSAYO GENERAL Sage -> Odoo 19 (RMS): carga TODO lo desarrollado en orden y resume los cuadres (OK/KO por bloque).
#
# Uso:   [VAR=...] ./run_all.sh            (BD nueva clonada de la copia de producción; 2 pasadas; la 2.ª debe dar 0 cambios)
# Solo LOCAL (contenedores odoo_19-*). Rechaza BDs que no sean de ensayo (rms_elocal_* / rms_e2e_* / rms_avisos_* / rms_soc_*) y la BD origen.
#
# Variables (todas opcionales):
#   DB            BD de trabajo                       (rms_elocal_e2e_<AAAAMMDD>)
#   SRC_DB        BD origen a clonar                  (rms_elocal_20261120 = copia neutralizada de producción)
#   FRESH=1       borra DB si existe (solo nombres *e2e*) y la vuelve a clonar; sin FRESH una DB existente se reutiliza
#   RUNS          nº de pasadas                       (2; la 2.ª y siguientes verifican 0 cambios)
#   SAGE_DIR      datos del cliente                   (~/Documentos/rms/sage: normalizado/, entrada/, calidad_terceros.xlsx, mapeo_*.csv)
#   INV_DIR       'Partidas de inventario <soc>.csv'  ($SAGE_DIR/entrada/2026-11-20c)
#   OUT           informes (fuera de git)             ($SAGE_DIR/e2e/<DB>)
#   DATA_DATE     fecha de los datos de cartera       (2026-11-20; también la fecha del asiento de apertura: OPEN_DATE)
#   ASSETS_CUTOFF corte de amortización               (2026-12-31)
#   ODOO_CT / DB_CT   contenedores Odoo y PostgreSQL  (odoo_19-odoo-1 / odoo_19-db-1)
#   D_SEPA=1      ejecuta el paso d_sepa (sufijo de acreedor/mandatos); por defecto NO (Jorge no emite recibos domiciliados)
#   D_SRC_DIR     entradas de D (Niveles analiticos, Calendario, Bancos) (se buscan bajo $SAGE/entrada)
#   OPENING       derivada (defecto: balance derivado de la cartera con PLUG en 129, SOLO para BDs de prueba)
#                 real    (asiento real de Sage: $SAGE_DIR/normalizado/Asiento apertura-Asientos contables.csv)
# Sale con código 0 solo si todos los bloques están OK y la 2.ª pasada tiene 0 cambios.
set -uo pipefail

H=$(cd "$(dirname "$0")" && pwd)
SAGE=${SAGE_DIR:-$HOME/Documentos/rms/sage}
NORM=$SAGE/normalizado
INV_DIR=${INV_DIR:-$SAGE/entrada/2026-11-20c}
SRC_DB=${SRC_DB:-rms_elocal_20261120}
DB=${DB:-rms_elocal_e2e_$(date +%Y%m%d)}
RUNS=${RUNS:-2}
DATA_DATE=${DATA_DATE:-2026-11-20}
OPENING=${OPENING:-derivada}
export ODOO_CT=${ODOO_CT:-odoo_19-odoo-1} DB_CT=${DB_CT:-odoo_19-db-1}
export ASSETS_CUTOFF=${ASSETS_CUTOFF:-2026-12-31}
export ODOO_EXTRA_PYTHONPATH=${ODOO_EXTRA_PYTHONPATH:-/tmp/b5libs}
OUT=${OUT:-$SAGE/e2e/$DB}
export APPLY=1 TAILN=5000

die() { echo "ERROR: $*" >&2; exit 2; }
psqlc() { docker exec "$DB_CT" psql -U odoo -d "${2:-$DB}" -At -c "$1"; }

# ---------------------------------------------------------------- seguridad
case "$DB" in rms_elocal_*|rms_e2e_*|rms_avisos_*|rms_soc_*|rms_jorge_*|rms_jorge2_*|rms_kutxa_*|rms-validacion) ;; *) die "DB '$DB' no es una BD de ensayo (rms_elocal_* / rms_e2e_* / rms_avisos_* / rms_soc_* / rms_jorge_* / rms_jorge2_*)";; esac
[ "$DB" != "$SRC_DB" ] || die "DB y SRC_DB no pueden ser la misma"
[ "$DB" != "rms" ] || die "nunca sobre la BD rms"
for c in "$ODOO_CT" "$DB_CT"; do
  [ "$(docker inspect -f '{{.State.Running}}' "$c" 2>/dev/null)" = true ] || die "el contenedor $c no está en marcha"
done
for f in "$NORM" "$INV_DIR" "$SAGE/calidad_terceros.xlsx" "$SAGE/mapeo_formas_pago.csv" "$SAGE/mapeo_modos_pago.csv"; do
  [ -e "$f" ] || die "falta $f"
done
mkdir -p "$OUT"
echo "== e2e DB=$DB origen=$SRC_DB salida=$OUT $(date '+%F %T')"

# ---------------------------------------------------------------- preparación (BD limpia, libs, módulos)
docker exec "$ODOO_CT" test -d "$ODOO_EXTRA_PYTHONPATH/schwifty" || {
  echo "-- schwifty no está en $ODOO_EXTRA_PYTHONPATH: se instala ahí (pip --target; en producción irá en los requirements de la imagen)"
  docker exec "$ODOO_CT" pip install -q --target "$ODOO_EXTRA_PYTHONPATH" schwifty || die "no se pudo instalar schwifty"
}
EXISTS=$(psqlc "select 1 from pg_database where datname='$DB'" postgres)
if [ -n "$EXISTS" ] && [ "${FRESH:-0}" = 1 ]; then
  case "$DB" in *e2e*|rms_avisos_*|rms_soc_*|rms_jorge_*|rms_jorge2_*|rms_kutxa_*) ;; *) die "FRESH solo borra BDs *e2e* / rms_avisos_* / rms_soc_* / rms_jorge_* / rms_jorge2_*";; esac
  docker exec "$DB_CT" dropdb -U odoo "$DB" || die "no se pudo borrar $DB (conexiones abiertas)"
  EXISTS=
fi
if [ -z "$EXISTS" ]; then
  echo "-- clonando $SRC_DB -> $DB"
  docker exec "$DB_CT" createdb -U odoo -T "$SRC_DB" "$DB" || die "no se pudo clonar (¿conexiones abiertas a $SRC_DB?)"
fi
need=""
for m in account_asset_management l10n_es_account_asset; do
  [ "$(psqlc "select state from ir_module_module where name='$m'")" = installed ] || need="$need,$m"
done
if [ -n "$need" ]; then
  echo "-- instalando módulos de activos: ${need#,}"
  docker exec -e PYTHONPATH="$ODOO_EXTRA_PYTHONPATH" "$ODOO_CT" odoo -d "$DB" -i "${need#,}" --stop-after-init --no-http \
    > "$OUT/install_modules.log" 2>&1 || die "falló la instalación de módulos (ver $OUT/install_modules.log)"
fi

# módulos de D (pagos/SEPA/SII). El core l10n_es_edi_sii no convive con el SII OCA: se desinstala solo si no tiene documentos EDI.
if [ "$(psqlc "select state from ir_module_module where name='l10n_es_edi_sii'")" = installed ]; then
  [ "$(psqlc "select count(*) from account_edi_document" 2>/dev/null || echo 0)" = 0 ] || die "l10n_es_edi_sii tiene documentos EDI: no se desinstala"
  echo "-- desinstalando l10n_es_edi_sii (0 documentos EDI; incompatible con el SII OCA)"
  echo "env['ir.module.module'].search([('name','=','l10n_es_edi_sii')]).button_immediate_uninstall()" \
    | docker exec -i -e PYTHONPATH="$ODOO_EXTRA_PYTHONPATH" "$ODOO_CT" odoo shell -d "$DB" --no-http > "$OUT/uninstall_edi_sii.log" 2>&1
  [ "$(psqlc "select state from ir_module_module where name='l10n_es_edi_sii'")" != installed ] || die "no se desinstaló l10n_es_edi_sii (ver $OUT/uninstall_edi_sii.log)"
fi
needd=""
for m in account_payment_order account_banking_mandate account_banking_sepa_credit_transfer account_banking_sepa_direct_debit l10n_es_aeat_sii_oca; do
  [ "$(psqlc "select state from ir_module_module where name='$m'")" = installed ] || needd="$needd,$m"
done
if [ -n "$needd" ]; then
  echo "-- instalando módulos de D: ${needd#,}"
  docker exec -e PYTHONPATH="$ODOO_EXTRA_PYTHONPATH" "$ODOO_CT" odoo -d "$DB" -i "${needd#,}" --stop-after-init --no-http \
    > "$OUT/install_modules_d.log" 2>&1 || die "falló la instalación de módulos de D (ver $OUT/install_modules_d.log)"
fi
# entradas de D reunidas en una carpeta (solo lectura sobre los originales)
D_IN=$OUT/d_in; mkdir -p "$D_IN"
for f in "Niveles analiticos.xlsx" "Calendario procesos fiscal contable.xlsx" "uid235_Bancos propios Lineas de credito.xlsx"; do
  src=$(find "$SAGE/entrada" -name "$f" -print -quit); [ -n "$src" ] || die "falta $f bajo $SAGE/entrada"
  cp -f "$src" "$D_IN/$f"
done

# fotos de la BD origen para los cuadres de «no se toca nada» (contactos previos)
python3 -I "$H/e2e_checks.py" source-snapshot "$SRC_DB" "$OUT/source_partners.tsv" || die "no se pudo leer $SRC_DB"

# ---------------------------------------------------------------- una pasada completa
plan5() { echo "$NORM/uid234_Plan de cuentas $1 19.11.26-INFORME.csv"; }
PLAN3="$NORM/uid234_Plan de cuentas RMS-ET-RJB 19.11.26-INFORME.csv"

run_pass() {  # $1 = n.º de pasada
  local R=$OUT/run$1; mkdir -p "$R"; : > "$R/steps.tsv"; local n=0
  step() {  # step NOMBRE REGEX_OK -- comando...   (guarda el log; ok si rc=0 y el log casa con REGEX_OK)
    local name=$1 rx=$2; shift 3; n=$((n+1)); local log; log=$(printf '%s/%02d_%s.log' "$R" "$n" "$name")
    local t0=$SECONDS; "$@" > "$log" 2>&1; local rc=$?
    local ok=KO; [ $rc -eq 0 ] && grep -qE "$rx" "$log" && ok=OK
    printf '%s\t%s\t%s\t%ss\n' "$name" "$ok" "$rc" $((SECONDS-t0)) >> "$R/steps.tsv"
    echo "   [$ok] $name ($((SECONDS-t0))s)"
  }
  local t_start; t_start=$(psqlc "select (now() at time zone 'utc')")
  echo "$t_start" > "$R/t_start"
  python3 -I "$H/e2e_checks.py" snapshot "$DB" "$R/snapshot_before.json"

  # 1) compañías y planes de las 5 sociedades de solo contabilidad
  step companies 'COMMITTED' -- "$H/run_companies.sh" "$DB" "$H/mapeo/sociedades_solo_contabilidad.csv" "$R/companies.csv"
  # 1b) NIF y domicilio (fiscal; social si difiere) de las 8 compañías
  step company_data 'COMMITTED' -- "$H/run_company_data.sh" "$DB" "${SAGE_MAPEO_DIR:-$SAGE/mapeo-local}/datos_sociedades.csv" "$R/company_data.csv"
  local kv key pl cid
  for kv in "meyer|MEYER SOUND ESPAN_A" "echeck|EUROPE CHECK" "esama|ESAMA" "ata|APLICACIONES TECNICAS ACUSTICAS_S.L" "pyme|PYME COACHING"; do
    key=${kv%%|*}; pl=${kv#*|}
    cid=$(psqlc "select res_id from ir_model_data where module='sage_mig' and name='company_$key' and model='res.company'")
    step "accounts_$key" 'COMMITTED' -- "$H/run_accounts.sh" "$DB" "$(plan5 "$pl")" "${cid:-0}:$key" "$R/accounts_$key.csv"
  done
  # 2) plan de cuentas RMS-ET-RJB (B3)
  step accounts_rmsetrjb 'COMMITTED' -- "$H/run_accounts.sh" "$DB" "$PLAN3" "1:rms,2:et,3:rjb" "$R/accounts_rmsetrjb.csv"
  # 3) formas/modos de pago, diarios (sin GR) y bancos
  step payment_terms 'APLICADO' -- env COMPANIES=1,2,3 "$H/run_payment_terms.sh" "$DB" "$SAGE"
  step journals 'APLICADO' -- env COMPANIES=1,2,3 "$H/run_journals.sh" "$DB" "$H/mapeo"
  step banks 'COMMITTED' -- "$H/run_banks.sh" "$DB" "$NORM/uid235_Bancos propios Lineas de credito-Hoja1.csv" "$H/mapeo/bancos_subcuentas.csv"
  # 4) proveedores y acreedores de los 6 orígenes; cliente de cartera que no estaba
  step partners 'COMMITTED' -- "$H/run_partners_all.sh" "$DB" "$NORM" "$SAGE/calidad_terceros.xlsx" "$SAGE/mapeo_formas_pago.csv" "$R/partners"
  step customers 'COMMITTED' -- "$H/run_customers.sh" "$DB" "$PLAN3" "430003213" "$R/customers.csv"
  # 5) activos de las 4 sociedades (RMS, ET, RJB, EUROPE CHECK)
  mkdir -p "$R/assets"
  step assets_convert '.' -- python3 -I "$H/assets_inventory_sage.py" "$INV_DIR" "$R/assets" "$ASSETS_CUTOFF"
  local ecid; ecid=$(psqlc "select res_id from ir_model_data where module='sage_mig' and name='company_echeck' and model='res.company'")
  step assets 'CONTROL OK' -- "$H/run_assets.sh" "$DB" "$R/assets/inventario.csv" "1:rms,2:et,3:rjb,${ecid:-0}:europe_check" "$R/assets/informe.csv" "$R/assets/saldos.csv"
  # 6) cartera, pólizas, hipoteca, pool y apertura
  mkdir -p "$R/cartera"
  if [ "$OPENING" = real ]; then
    step opening 'COMMITTED' -- "$H/run_opening_real.sh" "$DB" "$NORM/Asiento apertura-Asientos contables.csv" "$PLAN3" "$R/opening.csv" "$R/sin_emparejar.csv"
    step compare 'RESULT diferencia_total=0(\.0+)? OK' -- "$H/run_compare_real.sh" "$DB" "$NORM/Asiento apertura-Asientos contables.csv" "$PLAN3" "$R/compare"
  else
    step cartera_convert '.' -- python3 -I "$H/cartera_sage_real.py" "$NORM" "$R/cartera" "$DATA_DATE" "$DB"
    step opening 'COMMITTED' -- env OPEN_DATE="${OPEN_DATE:-$DATA_DATE}" "$H/run_opening.sh" "$DB" "$R/cartera/balance.csv" "$R/cartera/cartera.csv" "$R/opening.csv"
    local cap; cap=$(awk -F, '/hipoteca ET: capital pendiente Pool vs suma/{print $2}' "$R/cartera/cuadre_pool.csv")
    step loan 'COMMITTED' -- "$H/run_loan.sh" "$DB" "$R/cartera/hipoteca_cuadro.csv" 2 "${cap:-0}" "$R/loan.csv"
    step compare 'RESULT diferencia_total=0(\.0+)? OK' -- env OPEN_DATE="${OPEN_DATE:-$DATA_DATE}" "$H/run_compare.sh" "$DB" "$R/cartera/balance.csv" "$R/cartera/cartera.csv" "$R/compare"
  fi
  # 7) configuración D: analítica (15 de Sage + aplicabilidad), calendario fiscal, SEPA (solo informa/carga lo que tenga datos), SII OCA sin certificado.
  # Usuarios: no se ejecuta (los 17 ya existen; no se crea ni modifica ninguno).
  mkdir -p "$R/d"
  local s
  local dsteps="analytic calendar sii"; [ "${D_SEPA:-0}" = 1 ] && dsteps="analytic calendar sepa sii"   # SEPA/mandatos: Jorge no emite recibos domiciliados
  for s in $dsteps; do
    step "d_$s" '"apply": true' -- env OUT="$R/d" D_INPUTS="$D_IN" "$H/d/run_d.sh" "$DB" "$s"
  done
  python3 -I "$H/e2e_checks.py" snapshot "$DB" "$R/snapshot_after.json"
  python3 -I "$H/e2e_checks.py" changes "$DB" "$t_start" "$R/cambios.tsv"
}

for i in $(seq 1 "$RUNS"); do
  echo "== pasada $i/$RUNS"
  run_pass "$i"
done

# ---------------------------------------------------------------- cuadres y resumen único
python3 -I "$H/e2e_checks.py" summary "$DB" "$SRC_DB" "$OUT" "$RUNS" | tee "$OUT/RESUMEN.txt"
exit "${PIPESTATUS[0]}"
