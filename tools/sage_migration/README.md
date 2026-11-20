# Migración Sage → Odoo 19 (RMS · ET · RJB)

Scripts que se ejecutan con `odoo shell` dentro del contenedor (los `run_*.sh` hacen `docker cp` + `docker exec`).
Todos son **idempotentes**, **nunca borran** (crean / actualizan / archivan), usan xmlid `sage_mig.<cia>_<tipo>_<código>`
y **sin `APPLY=1` simulan** (rollback). La 2.ª ejecución con `APPLY=1` debe dar 0 cambios.
Los datos del cliente (CSV, xlsx, informes) viven fuera de git.

## Orden de ejecución

| # | Paso | Script | Entradas |
|---|------|--------|----------|
| 1 | Plan de cuentas (B3) | `run_accounts.sh BD PLAN.csv "1:rms,2:et,3:rjb" [INFORME.csv]` | `normalizado/uid234_Plan de cuentas RMS-ET-RJB …-INFORME.csv`; `mapping/account_types.csv` |
| 2 | Formas/modos de pago (B5) | `run_payment_terms.sh BD DIR_MAPEO` | `mapeo_formas_pago.csv`, `mapeo_modos_pago.csv` (revisados por Jorge; copia base en `mapeo/`) |
| 3 | Series → diarios de venta (B5) | `run_journals.sh BD DIR_MAPEO` | `mapeo_series.csv` |
| 4 | Bancos propios (B6) | `run_banks.sh BD BANCOS.csv [SUBCUENTAS.csv]` | `normalizado/uid235_Bancos propios Lineas de credito-Hoja1.csv` |
| 5 | Terceros (B4) | `run_partners.sh BD DIR_NORMALIZADO CALIDAD.xlsx MAPEO_FORMAS_PAGO.csv DIR_SALIDA` | `normalizado/` (plan + `uid235_Proveedores RMS-ET-RJB.csv`), `calidad_terceros.xlsx` (B2), `mapeo_formas_pago.csv`, `mapping/tipo_iva_posicion_fiscal.csv` |
| 6 | Activos (B8) | `run_assets.sh BD INVENTARIO.csv "1:rms,2:et,3:rjb" [INFORME.csv] [SALDOS.csv]` | inventario de inmovilizado (ver `b8/formato_entrada.md`) |
| 7 | Apertura 01/01/2027 (B7) | `run_opening.sh BD BALANCE.csv CARTERA.csv [INFORME.csv]` | balance de sumas y saldos + cartera (ver `b7/formato_entrada.md`) |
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
| `SAGE_REACTIVATE` | partners | `0` (defecto): un contacto archivado que empareja por NIF se **enlaza y sigue archivado** · `1` lo reactiva |
| `SAGE_BLOCK` | partners | tipos de duda de B2 que bloquean la migración, separados por `\|` (`''` = ninguno; defecto: sin NIF, NIF placeholder/incorrecto, mismo NIF/nombre distinto…) |
| `SAGE_FP_APPLY` | partners | `0` (defecto): **simula** las posiciones fiscales por «Tipo iva» y las lista en `posiciones_fiscales_propuesta.csv` sin aplicarlas · `1` las asigna (solo si el contacto no tiene posición en esa compañía) |
| `SAGE_FP_MAP` | partners | tabla de reglas (por `run_partners.sh` va `mapping/tipo_iva_posicion_fiscal.csv`) |
| `SAGE_COMPANIES`, `SAGE_REF_FIELD`, `SAGE_REF_MODE` | partners | compañías para propiedades, campo del código Sage (`ref`), código principal o todos |
| `ASSETS_CUTOFF` | assets | fecha de corte de amortización (defecto 2026-12-31) |
| `OPEN_MODE` | opening | `provisional` (defecto, balance pre-cierre) · `ajuste` (balance definitivo) |
| `OPEN_DATE`, `OPEN_COMPANIES` | opening, compare | fecha de apertura (defecto 2027-01-01) y compañías (`1:rms,2:et,3:rjb`) |

## Posición fiscal por «Tipo iva» (B4)

El plan de Sage trae `Tipo iva` por tercero: `0` = IVA normal (península), `6` = sin IVA nacional (Portugal/UE, Canarias,
Ceuta/Melilla y otros extranjeros), vacío = sin dato. `mapping/tipo_iva_posicion_fiscal.csv` (`orden, tipo_iva, zona,
nif_prefijo, posicion_fiscal, nota`) se evalúa de arriba abajo y gana la primera regla que encaja. `zona` se deduce de
país/provincia/CP: `canarias_ceuta_melilla`, `ue`, `no_ue`, `es_peninsula`, `desconocida`. Propuesta inicial:
tipo 6 + Canarias/Ceuta/Melilla → *Régimen Extracomunitario* (l10n_es no tiene posición propia); + UE → *Régimen
Intracomunitario*; + resto del mundo → *Régimen Extracomunitario*; tipo 6 peninsular o sin país → sin asignación (revisar).
**Pendiente de confirmación de Jorge**: mientras tanto `SAGE_FP_APPLY=0` solo lista. Se edita la tabla, no el código.

## Salidas

* `run_accounts.sh`: CSV de detalle (acción, código Sage/Odoo, tipo, nombre).
* `run_partners.sh` (carpeta de salida): `detalle.csv`, `dudas_jorge.xlsx`, `posiciones_fiscales_propuesta.csv`.
* `run_opening.sh` / `run_assets.sh` / `run_compare.sh`: CSV/MD de informe con totales y descuadres.
