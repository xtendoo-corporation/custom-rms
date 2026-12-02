# RMS · ajustes terceros / P&G (2-dic-2026)
`run.py local|prod script [VAR=1] [--input snap.json] [--snap salida.json]` (local: DB=rms_ensayo_maria_20261202; prod: SSH + rms-odoo-1).
- `terceros.py` Juan Guerrero (22805) y Digi-Key (27894) vuelven a la cuenta a pagar del snapshot previo (cías 1-3). Sin APPLY=1 hace rollback.
- `pyg.py` instancias MIS «P&G PYMEs · <cía>» y «P&G Completo · <cía>» en las 8 compañías; defecto PYMEs, Meyer (4) Completo (campo Secuencia).
- `verificar_pyg.py` (solo lectura) como María: abre/computa/exporta xlsx+pdf cada instancia y prueba el filtro analítico.
- `dump_payables.py`, `inv_mis.py`: lectura.
Revertir terceros: `run.py prod terceros.py APPLY=1 --input ~/backups/rms/rms-contabilidad_pre-ajustes-terceros_20261202.json`
(restaura Juan→snapshot de hoy y Digi-Key→snapshot de hoy, es decir el estado anterior a ESTE ajuste: usar el .json pre-ajustes, no el de correccion-cuentas).
