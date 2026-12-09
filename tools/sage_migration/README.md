# Migración Sage → Odoo 19 (RMS · ET · RJB)

Scripts que se ejecutan con `odoo shell` dentro del contenedor (los `run_*.sh` hacen `docker cp` + `docker exec`).
Todos son **idempotentes**, **nunca borran** (crean / actualizan / archivan), usan xmlid `sage_mig.<cia>_<tipo>_<código>`
y **sin `APPLY=1` simulan** (rollback). La 2.ª ejecución con `APPLY=1` debe dar 0 cambios.
Los datos del cliente (CSV, xlsx, informes) viven fuera de git.

**Mapeos con datos reales (fuera de git).** `mapeo_avisos_jorge.csv`, `paises_por_nif.csv` y `datos_sociedades.csv` (NIF, domicilios) NO se versionan (`mapeo/.gitignore`).
Los scripts los leen de `SAGE_MAPEO_DIR` (defecto `~/Documentos/rms/sage/mapeo-local`); `SAGE_AVISOS` / `SAGE_PAISES_NIF` siguen permitiendo una ruta explícita.
El resto de CSV de `mapeo/` (series, formas/modos de pago, sociedades solo contabilidad, bancos con 4 últimos dígitos) sí están en el repo.

## Ensayo general (todo de una vez)

`D_SEPA=1` activa el paso SEPA (desactivado por defecto: Jorge no emite recibos domiciliados; sin sufijo ni mandatos).
`FRESH=1 ./run_all.sh` clona la BD de producción local (`rms_elocal_20261120`) a `rms_elocal_e2e_<fecha>`, carga todo lo de la tabla de abajo en orden,
repite una 2.ª pasada (debe dar 0 cambios) y escribe un resumen único OK/KO por bloque en `$SAGE_DIR/e2e/<BD>/RESUMEN.txt` (`e2e_checks.py`).
Variables y detalles en la cabecera de `run_all.sh`. Serie GR: no se crea (`journals.py` la retira si existe). Diario INV de plantilla de Odoo: `journals.py` lo borra (sin apuntes) o lo archiva y renombra (con apuntes) en todas las sociedades; el calendario fiscal queda privado (solo seguidores: dani@rmsproaudio.com).
`cleanup_formacion.py`: retira de una BD de ensayo los datos «FORM - »/«FORM-» de la formación (borra o archiva; nunca toca xmlid `sage_mig`). `schwifty` debe ir en los requirements de la imagen (`requirements.txt`).

## Orden de ejecución

| # | Paso | Script | Entradas |
|---|------|--------|----------|
| 1 | Plan de cuentas (B3) | `run_accounts.sh BD PLAN.csv "1:rms,2:et,3:rjb" [INFORME.csv]` | `normalizado/uid234_Plan de cuentas RMS-ET-RJB …-INFORME.csv`; `mapping/account_types.csv` |
| 2 | Formas/modos de pago (B5) | `run_payment_terms.sh BD DIR_MAPEO` | `mapeo_formas_pago.csv`, `mapeo_modos_pago.csv` (revisados por Jorge; copia base en `mapeo/`). **JN, JP y RE → plazo único `Transferencia` (100 % a 0 días = fecha de factura) y modo transferencia** (xmlid `sage_mig.rmsetrjb_payterm_transferencia`; Jorge 24-nov). Afecta a proveedores/acreedores en el flujo normal |
| 2b | Clientes JN/JP/RE (SCRIPT APARTE, NO en `run_all.sh`) | `[APPLY=1] run_customers_payterm.sh BD PLAN_RMS-ET-RJB-INFORME.csv [SALIDA.csv]` | Solo rellena el plazo `Transferencia` (compañías 1,2,3) de clientes SIN plazo con forma JN/JP/RE; dry-run por defecto, idempotente; omite archivados, ambiguos y los que ya tienen plazo |
| 3 | Series → diarios de venta (B5) | `run_journals.sh BD DIR_MAPEO` | `mapeo_series.csv` |
| 4 | Bancos propios (B6) | `run_banks.sh BD BANCOS.csv [mapeo/bancos_subcuentas.csv]` | `normalizado/uid235_Bancos propios Lineas de credito-Hoja1.csv`. `mapeo/bancos_subcuentas.csv` (cia,iban4,divisa,subcuenta,accion): cuentas de moneda extranjera 573 (ET USD …5855 → 573000001; RJB GBP …0116 → 573000002; RMS CaixaBank USD …2025 → 573000006 y GBP …1924 → 573000007; Kutxabank USD …2111 → 573000008 «573.8», Jorge 25-nov; la cuenta no está aún en el plan de Sage, `banks.py` la crea vacía en Odoo si falta; Jorge la crea en Sage y traspasa el saldo) y `no_cargar` (RJB Bankinter EUR …5394 y GBP …0293: no existen en Sage, se crearán en Odoo). El resto, 572000 como marcador (Jorge 24-nov) |
| 5 | Proveedores (400) y acreedores (410) (B4; los clientes 430/431 NO se tocan, ya están en Odoo; las demás 40x/41x tampoco) | `run_partners.sh BD DIR_NORMALIZADO CALIDAD.xlsx MAPEO_FORMAS_PAGO.csv DIR_SALIDA` | `normalizado/` (plan + `uid235_Proveedores RMS-ET-RJB.csv`), `calidad_terceros.xlsx` (B2, solo proveedores y acreedores), `mapeo_formas_pago.csv` |
| 5c | Avisos de Jorge (decisiones 24-nov) | `$SAGE_MAPEO_DIR/mapeo_avisos_jorge.csv` (fuera de git; generado con `python3 -I avisos_mapeo.py REVISADO.csv [ORIGINAL.csv]`; una fila por aviso, clave origen+código+rol, acción normalizada) y `SAGE_AVISOS` en `run_partners.sh` (activo por defecto) | `eliminar` (391): no se importa · `dejar_sin_cif` (10): sin NIF y sin IBAN · `cargar_sin_cif` (35): sin NIF · `volver_a_cargar` (90): NIF revisado normalizado (espacios, `.`/`,` finales) · `cif_ok` (16): NIF tal cual · `los_dos_correctos`/`no_veo_duplicado`: se cargan los dos. Precedencia si una cuenta tiene varios avisos: eliminar > dejar_sin_cif > cargar_sin_cif > volver_a_cargar > cif_ok. Mismo NIF/nombre con `cif_ok` o consulta: cuentas SEPARADAS. Sin `APPLY=1`, `avisos_cambios.csv` = cambios previstos (dry-run); `avisos_fallos_nif.csv` lista los NIF que Odoo rechazaría con validación (se cargan igualmente). Las cuentas resueltas ya no salen en `avisos.csv`. Las 5 sociedades de solo contabilidad crean contactos PROPIOS (company_id de su sociedad) y no se unen por NIF con los del grupo |
| 5a | Los 6 orígenes de golpe (nada bloquea) | `run_partners_all.sh BD NORM CALIDAD.xlsx MAPEO_FP.csv DIR_SALIDA` | ver script |
| 5b | Sociedades de solo contabilidad (Meyer, Europe Check, ESAMA, ATA, Pyme Coaching) | `run_companies.sh BD [mapeo/sociedades_solo_contabilidad.csv] [DETALLE]` y luego, por sociedad, `run_accounts.sh BD PLAN_8_DIG.csv "<id>:<clave>"` y `SAGE_COMPANIES="" SAGE_ORIGIN=… SAGE_CIA=<clave> SAGE_PLAN_FILE=… [SAGE_PROV_FILE=…] run_partners.sh BD NORM - - SALIDA` | planes `uid234_Plan de cuentas <SOCIEDAD>…`; ficha de proveedor solo la de Europe Check. Sin ventas ni compras (diarios venta/compra y almacén archivados), sin NIF de sociedad |
| 6 | Activos (B8) | `run_assets.sh BD INVENTARIO.csv "1:rms,2:et,3:rjb" [INFORME.csv] [SALDOS.csv]` | inventario de inmovilizado (ver `b8/formato_entrada.md`) |
| 6a | Terrenos (cuenta 210x sin vida útil ni %) | dentro de `assets_inventory_sage.py` + `assets.py` | Ficha de activo con perfil `Terrenos (no amortizables)` (método `linear-limit`, residual = 100 % del coste): ficha abierta, 0 líneas de amortización. Hoy: 3 terrenos de EUROPE CHECK (21000000, 308.125,43 €) |
| 6b | Activos desde el inventario REAL de Sage («Partidas de inventario <soc>.csv») | `python3 -I assets_inventory_sage.py DIR_ENTRADA DIR_SALIDA [CORTE]` y luego `run_assets.sh` con su `inventario.csv` y `saldos.csv` | Respeta método (lineal), periodicidad mensual/anual, vida útil/%, cuentas 28x/68x por elemento (un perfil por terna de cuentas) y el cuadro futuro tal como figura en el Excel; cuentas archivadas (`NO USAR`) = ficha descartada y listada (`ASSETS_USE_ARCHIVED=1` las admite); `correcciones.csv` lista las cuentas de ficha corregidas |
| 6c | Cartera real, pólizas y préstamo | `python3 -I cartera_sage_real.py DIR_NORMALIZADO DIR_SALIDA FECHA BD` -> `cartera.csv`, `balance.csv` (derivado, con PLUG en 129 solo para la prueba local), `hipoteca_cuadro.csv`, `cuadre_pool.csv`; `OPEN_DATE=FECHA run_opening.sh BD balance.csv cartera.csv` (tipo nuevo `financiacion`: una línea por disposición de póliza en 5200x con el banco y su vencimiento) y `run_loan.sh BD hipoteca_cuadro.csv COMPANY CAPITAL` (cuotas en borrador, capital 520/170, intereses 662, banco 572) |
| 7 | Apertura 01/01/2027 (B7) | `run_opening.sh BD BALANCE.csv CARTERA.csv [INFORME.csv]` | balance de sumas y saldos + cartera (ver `b7/formato_entrada.md`) |
| 7b | Apertura desde el asiento REAL de Sage (B7) | `run_opening_real.sh BD ASIENTO.csv PLAN.csv [INFORME.csv] [SIN_EMPAREJAR.csv]` | listado «ASIENTOS CONTABLES» en CSV (un asiento, Debe/Haber en formato español) + plan de cuentas INFORME. Subcuentas de tercero → cuenta base + contacto (xmlid B4 > NIF del plan > `ref`); sin cartera: vencimiento único = fecha del asiento; sin contacto → línea sin partner y listada en SIN_EMPAREJAR. Fecha = la del asiento (`OPEN_DATE` la fuerza) |
| 8b | Comparador con el asiento real | `run_compare_real.sh BD ASIENTO.csv PLAN.csv PREFIJO_INFORME` | los mismos ASIENTO y PLAN |
| 8 | Comparador Sage vs Odoo (B7) | `run_compare.sh BD BALANCE.csv CARTERA.csv PREFIJO_INFORME [BANCOS_CERT.csv]` | los mismos balance y cartera |

Los pasos 2–3 y 4 solo dependen de las compañías; el 5 necesita 1–2 (plazos y modos de pago) y el 7 necesita 1, 5 y 4.
`payment_terms.py` y `journals.py` también generan en el host las tablas de mapeo: `python3 -I payment_terms.py build --src normalizado --out DIR`.

## Variables

| Variable | Scripts | Efecto |
|----------|---------|--------|
| `APPLY` | todos | `1` aplica (commit); si no, simula y hace rollback |
| `ODOO_EXTRA_PYTHONPATH` | todos | se pasa como `PYTHONPATH` al shell de Odoo; `/tmp/b5libs` aporta `schwifty` (IBAN) sin instalar nada en el contenedor |
| `ODOO_CT` | todos | contenedor Odoo (defecto `odoo_19-odoo-1`) |
| `SAGE_CODE_MODE` | accounts | `sage` (defecto: longitud Sage de 9/8 dígitos, las cuentas l10n_es se rellenan con ceros) · `l10n` (mantiene códigos l10n_es) |
| `SAGE_IVA` | accounts | `base` (defecto): **IVA a la manera de Odoo**, NO se crean las subcuentas por tipo de Sage 472xxxxxx, 477xxxxxx, 4750xxxxx, 4751xxxxx (se listan como `AGREGADA_BASE` en el informe; B7 agrega sus saldos a 472000/477000/475000/475100 y los impuestos de l10n_es apuntan a esas bases) · `accounts` las crea |
| `SAGE_TERCEROS`, `SAGE_NAMES`, `SAGE_MAP_ONLY`, `SAGE_LABEL` | accounts | subcuentas de tercero (`common`/`accounts`), nombre Sage o l10n_es, solo informe de mapeo de otras sociedades |
| `COMPANIES` | payment_terms, journals | ids o nombres, defecto todas |
| `SAGE_REACTIVATE` | partners | `0` (defecto): un contacto archivado que empareja por NIF se **enlaza y sigue archivado** · `1` lo reactiva. El emparejado por NIF encuentra cualquier contacto existente (cliente o no, activo o archivado) y nunca crea otro |
| `SAGE_BLOCK` | partners | tipos de duda que bloquean la migración, separados por `\|` (defecto `""` = ninguno: se importa todo; las dudas salen en `avisos.csv` y como nota en el contacto) |
| `SAGE_COMPANIES`, `SAGE_REF_FIELD`, `SAGE_REF_MODE` | partners | compañías para propiedades, campo del código Sage (`ref`), código principal o todos |
| `ASSETS_CUTOFF` | assets | fecha de corte de amortización (defecto 2026-12-31) |
| `OPEN_MODE` | opening | `provisional` (defecto, balance pre-cierre) · `ajuste` (balance definitivo) |
| `OPEN_DATE`, `OPEN_COMPANIES` | opening, compare | fecha de apertura (defecto 2027-01-01) y compañías (`1:rms,2:et,3:rjb`) |

## Salidas

* `run_accounts.sh`: CSV de detalle (acción, código Sage/Odoo, tipo, nombre).
* `run_partners.sh` (carpeta de salida): `detalle.csv`, `dudas_jorge.xlsx` (solo proveedores/acreedores), `terceros_sin_nif.csv`, `propuesta_emparejar_por_nombre.csv` (terceros sin NIF con contacto de nombre normalizado idéntico; solo propuesta, no se aplica). Los contadores `previo_cliente_*` / `previo_sin_mas_*` dicen cuántos terceros de Sage coinciden con un contacto previo que ya es cliente (customer_rank>0, facturas de cliente o NIF de una cuenta 430/431 de Sage) o no.
* `run_opening.sh` / `run_assets.sh` / `run_compare.sh`: CSV/MD de informe con totales y descuadres.
