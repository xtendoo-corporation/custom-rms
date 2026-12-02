# scripts/rms_impuestos — ensayo local impuestos + informes (2-dic-2026)
SOLO LOCAL (`run.py` no tiene modo prod). Uso: `DB=<copia> ./run.py <script>.py [VAR=valor]` (el contenedor odoo_19-odoo-1 debe tener /tmp/imp_addons con enlaces a todos los repos y el worktree en /tmp/imp_rms; ver informe).
Copias: `rms_imp_20261202` (bloque 1), `rms_inf_20261202` (bloque 2), `rms_rrhh_20261202` (bloque 3), todas `createdb -T rms_ensayo_maria_20261202`.

| Script | Qué hace | Aplicable a prod tras OK de Dani |
|---|---|---|
| crear_facturas.py | 12 facturas modelo (+2 ventas UE/export) por ORM, marcadas ENSAYO-IMP-xx | NO (datos de ensayo) |
| m303_full.py | 303 3T/4T: calcula, cuadra con mayor 472/477, confirma, asiento de liquidación, exporta BOE | NO (ensayo) |
| modelos_resto.py, m349_390.py | 111, 115, 349, 390 | NO (ensayo) |
| sii_xml.py, sii_hook.py | XML SII sin enviar (solo lectura) / hook de rms_sii_defaults | hook: lo hace el módulo al instalarse |
| config_intrastat.py | Incoterm EXW por defecto y FP UE marcadas Intrastat; recalcula campo almacenado | SÍ (config) |
| intrastat.py | Códigos HS de las facturas, declaraciones 11/2026 (llegadas y expediciones) | NO (ensayo; peso 1 kg de prueba) |
| mis_balances.py `APPLY=1` | Instancias «Balance PYMEs/Completo · cía» (defecto PYMEs; Meyer Completo) + totales | SÍ (config; probar antes en copia) |
| mis_totales.py, mis_cuadre.py, mis_analitica.py, mis_export.py | Cuadre balance/P&G vs mayor, filtro analítico, PDF/XLSX como María | solo lectura |
| informes_oca.py, informes_cuadre.py | Sumas y saldos, Mayor, Diario: HTML/PDF/XLSX y cuadre | solo lectura |
| margenes.py, comisiones.py, amortizaciones.py, existencias.py, rrhh.py | Pruebas de flujo (31, 33, 20, 32, 36-39) | NO (ensayo) |
Los módulos (sale_margin, account_invoice_margin, sale_commission_oca, account_commission_oca) se instalaron en la copia con `odoo -i`; en prod = instalar tras OK.
